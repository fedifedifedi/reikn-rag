"""Démo Gradio : assistant de due diligence documentaire (question -> réponse sourcée et vérifiée).

Usage : python app.py   puis ouvrir http://127.0.0.1:7860
        (option : --port 7861 ; liens directs : ?q=11&run=1&cache=1&model=..., ?tab=eval, ?tab=corpus)

Trois onglets :
  - Assistant  : même chaîne que `python -m src.pipeline --mode improved` (recherche hybride, LLM,
                 vérificateur de citations, une nouvelle tentative, sinon « je ne trouve pas »).
                 Une frise suit les 4 étapes RÉELLES du pipeline (rappel on_step de answer_question).
                 Les réponses déjà calculées sont relues depuis le cache disque (.cache/llm/) ;
                 case « Cache seulement » : aucun appel à l'API.
  - Évaluation : tableau avant / après lu depuis outputs/ (eval_before.csv / eval_after.csv,
                 produits par `python eval/eval.py`).
  - Corpus     : les 4 PDF, leur nombre de pages et les pages en image (non lues : pas d'OCR).

Design : thème Gradio personnalisé + ui/style.css (css=) + ui/effects.js (head=), sans dépendance externe
hormis les polices Google. Tout texte venant des documents ou du LLM est échappé (html.escape).
"""

import argparse
import functools
import json
import os
import queue
import threading
import time
from html import escape
from pathlib import Path

import gradio as gr
import openai
import pandas as pd
import pymupdf
from dotenv import load_dotenv
from PIL import Image

from eval.eval import evaluate, load_manual, prices_for, summarize
from scripts.download_pdfs import CORPUS
from scripts.find_image_pages import analyse_pdf
from src.llm import LLMClient
from src.pipeline import answer_question
from src.retrieve import TOP_K, Retriever
from src.verify import _NUMBER, QUOTE_MIN_SCORE, canonical_number, numbers_in

ROOT = Path(__file__).resolve().parent
PDF_DIR = ROOT / "data" / "pdfs"
OUTPUTS = ROOT / "outputs"
UI_DIR = ROOT / "ui"
load_dotenv(ROOT / ".env")
# Sans clé d'API (ex. clone sans .env) : « Cache seulement » coché d'office, les 20 questions du test sont en cache.
NO_API_KEY = not os.getenv("LLM_API_KEY")

QUESTIONS = json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))
QUESTION_BY_ID = {q["id"]: q["question"] for q in QUESTIONS}
# Cartes de questions : libellé court (la question complète s'affiche au survol et dans le champ).
# Tous les libellés sont rédigés de la même façon : rien n'indique les questions dont la réponse est absente.
SHORT_LABELS = {
    1: "CA consolidé 2024", 2: "Perte nette part du groupe", 3: "Effectif et baisse en 2024",
    4: "Trésorerie, dettes, endettement net", 5: "CA consolidé 2025", 6: "ISIN, mnémonique et marché",
    7: "CA 2024 et progression", 8: "CA réalisé en France", 9: "Acquisitions à 100 % en 2024",
    10: "Résultat net et EBITDA", 11: "Prix d'acquisition PRIUM", 12: "Siège, capital et ISIN",
    13: "CA 2024 et croissance organique", 14: "CA par zone géographique", 15: "Siège social et RCS",
    16: "Résultat net des entreprises intégrées", 17: "Marché et code ISIN",
    18: "Ce qui est confidentiel", 19: "Copies et durée de confidentialité", 20: "Droit applicable et tribunal",
}
QUESTION_GROUPS = [("A", "BIOSYNEX", range(1, 7)), ("B", "FREELANCE.COM", range(7, 13)),
                   ("C", "Spineway", range(13, 18)), ("D", "NDA", range(18, 21))]
DOC_OF_QUESTION = {qid: doc_id for doc_id, _, ids in QUESTION_GROUPS for qid in ids}
DOC_NAMES = {doc_id: name for doc_id, name, _ in QUESTION_GROUPS}
DOCS = {  # id -> (nom lisible, description courte)
    "A": ("BIOSYNEX", "Rapport financier annuel 2024"),
    "B": ("FREELANCE.COM", "Rapport annuel 2024"),
    "C": ("Spineway", "Comptes consolidés au 31/12/2024"),
    "D": ("European IP Helpdesk", "Accord de confidentialité mutuel (NDA), modèle 2021, en anglais"),
}

# Petites icônes SVG maison (trait fin), colorées en doré par le CSS.
ICON_DOC = ('<svg viewBox="0 0 24 24"><path d="M6 2.8h8l4 4v14.4H6z"/><path d="M14 2.8v4h4"/>'
            '<path d="M8.8 11h6.4M8.8 14.2h6.4M8.8 17.4h4"/></svg>')
ICON_SEARCH = '<svg viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5.5 5.5"/></svg>'
ICON_CHART = '<svg viewBox="0 0 24 24"><path d="M3 20h18"/><path d="M5 16l4.5-5 3.5 3 6-7"/></svg>'
ICON_CHECK = ('<svg viewBox="0 0 24 24"><circle class="ring" cx="12" cy="12" r="10"/>'
              '<path class="tick" d="M7.5 12.5l3 3 6-6.5"/></svg>')
ICON_WARN = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/><path d="M12 7v6.5M12 16.6v.2"/></svg>'
ICON_DONE = '<svg viewBox="0 0 24 24"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>'


def pdf_url(doc_id: str, page: int | None = None) -> str | None:
    """Lien vers le PDF à la page donnée : copie locale servie par Gradio, sinon URL officielle.
    « #page=N » est compris par les lecteurs PDF des navigateurs (Chrome, Edge, Firefox)."""
    if doc_id not in CORPUS:
        return None
    local = PDF_DIR / CORPUS[doc_id][0]
    url = f"/gradio_api/file={local.as_posix()}" if local.exists() else CORPUS[doc_id][1]
    return url + (f"#page={page}" if page else "")


def thousands(n: int) -> str:
    return f"{n:,}".replace(",", " ")  # 12 345 : espace fine insécable, à la française


def decimal(x: float, digits: int) -> str:
    return f"{x:.{digits}f}".replace(".", ",")  # 24,3 s


# --------------------------------------------------------------------------------------------------
# Thème (couleurs de base des composants Gradio) ; le reste du style est dans ui/style.css
# --------------------------------------------------------------------------------------------------
BG, NAVY, TEXT, MUTED, BORDER, GOLD = "#0b0b0c", "#0f1f3d", "#f4f1ea", "#b3aea4", "rgba(255,255,255,.12)", "#c8a96a"


# Échelle « text_lg » de Gradio agrandie d'environ 10 % : plus lisible en visio.
TEXT_SIZE = gr.themes.Size(xxs="11px", xs="13px", sm="15.5px", md="17.5px", lg="22px", xl="26.5px", xxl="31px")


def build_theme() -> gr.themes.Base:
    theme = gr.themes.Base(
        font=[gr.themes.GoogleFont("Inter"), "ui-sans-serif", "system-ui", "sans-serif"],
        font_mono=[gr.themes.GoogleFont("JetBrains Mono"), "ui-monospace", "monospace"],
        text_size=TEXT_SIZE,
        radius_size=gr.themes.sizes.radius_lg,
    )
    # Mêmes couleurs en mode clair et sombre : l'apparence ne dépend pas du réglage du navigateur.
    values = {
        "body_background_fill": BG, "body_text_color": TEXT, "body_text_color_subdued": MUTED,
        "background_fill_primary": "transparent", "background_fill_secondary": NAVY,
        "block_background_fill": "transparent", "block_border_color": BORDER, "block_border_width": "1px",
        "block_label_background_fill": "transparent", "block_label_text_color": MUTED,
        "block_title_text_color": MUTED, "block_info_text_color": MUTED, "border_color_primary": BORDER,
        "panel_background_fill": "transparent", "panel_border_color": BORDER,
        "input_background_fill": "rgba(16,18,24,.72)", "input_background_fill_focus": "rgba(20,22,30,.85)",
        "input_border_color": BORDER, "input_border_color_focus": GOLD, "input_placeholder_color": "#77736b",
        "color_accent_soft": "rgba(200,169,106,.18)", "link_text_color": TEXT,
        "link_text_color_hover": GOLD, "link_text_color_visited": TEXT,
        "checkbox_background_color": "#121316", "checkbox_border_color": "#5a5c63",
        "checkbox_background_color_selected": GOLD, "checkbox_border_color_selected": GOLD,
        "checkbox_label_background_fill": "transparent", "checkbox_label_text_color": TEXT,
        "button_primary_background_fill": TEXT, "button_primary_background_fill_hover": "#ffffff",
        "button_primary_text_color": "#0b0b0c", "button_primary_border_color": TEXT,
        "button_secondary_background_fill": "transparent", "button_secondary_background_fill_hover": "rgba(255,255,255,.05)",
        "button_secondary_text_color": TEXT, "button_secondary_border_color": "rgba(255,255,255,.28)",
        "table_even_background_fill": "transparent", "table_odd_background_fill": "rgba(255,255,255,.02)",
        "table_border_color": BORDER, "block_shadow": "none",
    }
    return theme.set(**values, **{f"{k}_dark": v for k, v in values.items()},
                     color_accent=GOLD,  # ces réglages n'ont pas de variante « _dark » shadow_drop="none", shadow_drop_lg="none",
                     button_border_width="1px", button_border_width_dark="1px",
                     form_gap_width="0px", layout_gap="18px",
                     button_large_radius="999px", button_medium_radius="999px", button_small_radius="999px",
                     button_large_padding="14px 36px", button_large_text_weight="500")


# Question complète de chaque carte, pour l'info-bulle posée par ui/effects.js (attribut title).
RK_QUESTIONS_JS = json.dumps({f"rk-q{qid}": text for qid, text in QUESTION_BY_ID.items()}, ensure_ascii=False)
HEAD = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
        '<link href="https://fonts.googleapis.com/css2?family=Instrument+Serif:ital@0;1&display=swap" rel="stylesheet">'
        f"<script>window.RK_QUESTIONS = {RK_QUESTIONS_JS};</script>"
        f"<script>{(UI_DIR / 'effects.js').read_text(encoding='utf-8')}</script>")
CSS = (UI_DIR / "style.css").read_text(encoding="utf-8")


# --------------------------------------------------------------------------------------------------
# Onglet Assistant
# --------------------------------------------------------------------------------------------------
class CacheMiss(Exception):
    """La réponse n'est pas dans le cache et les appels à l'API sont désactivés."""


class CacheOnlyLLM(LLMClient):
    """Client qui refuse tout appel réel : ne sert que les réponses déjà en cache.
    Aucune clé d'API n'est demandée : la démo tourne depuis un clone, sans compte chez le fournisseur."""

    def __init__(self, model: str | None = None) -> None:  # pas de super().__init__ : il exige LLM_API_KEY
        load_dotenv(ROOT / ".env")
        self.model = model or os.getenv("LLM_MODEL", "openai/gpt-oss-120b")

    def complete(self, messages: list[dict], **params) -> dict:
        payload = {"model": self.model, "messages": messages, **params}  # même clé de cache que LLMClient
        if not self._cache_path(payload).exists():
            raise CacheMiss()
        return super().complete(messages, **params)


retriever = Retriever()  # chargé une fois au démarrage (index BM25 + embeddings)
# Préchauffage : la 1re recherche charge le modèle d'embeddings (~20 s) ; on la fait avant d'ouvrir la page.
retriever.search("préchauffage", k=1)
N_PAGES = len({(c["doc"], c["page"]) for c in retriever.chunks})

# Frise : (clé d'étape envoyée par answer_question, libellé affiché)
STEPS = [("search", "Recherche"), ("retrieved", "Extraits retenus"), ("generate", "Rédaction"),
         ("verify", "Vérification")]
STEP_INDEX = {key: i for i, (key, _) in enumerate(STEPS)}
MIN_STEP_S = 0.8  # durée minimale d'affichage d'une étape : lisible même quand la réponse vient du cache


def message_card(text: str) -> str:
    return f'<div class="rk-card rk-reveal"><p class="rk-empty">{escape(text)}</p></div>'


def steps_html(current: int, details: dict[int, str]) -> str:
    """Les 4 étapes : faites (dorées), en cours (pulsation), à venir (grises). current = -1 : toutes au repos."""
    items = []
    for i, (_, label) in enumerate(STEPS):
        state = "done" if i < current else ("active" if i == current else "todo")
        dot = ICON_DONE if state == "done" else ""
        items.append(f'<div class="rk-step {state}"><span class="dot">{dot}</span><span class="bar"></span>'
                     f'<div class="name">{escape(label)}</div><div class="detail">{escape(details.get(i, ""))}</div></div>')
    return f'<div class="rk-steps">{"".join(items)}</div>'


def progress_html(current: int, details: dict[int, str]) -> str:
    """Frise pendant le traitement (le fond animé réagit à la présence d'une étape .active)."""
    return (f'<div class="rk-card active"><div class="rk-eyebrow">{ICON_SEARCH}Traitement en cours</div>'
            f'{steps_html(current, details)}</div>')


# Frise au repos : ce que fait chaque étape (aucune étape .active, le fond reste calme).
IDLE_DETAILS = {0: f"{N_PAGES} pages", 1: f"les {TOP_K} plus pertinents", 2: "réponse + citations",
                3: "page et chiffres"}


def idle_html(message: str = "Choisissez une question à gauche, ou tapez la vôtre.") -> str:
    return (f'<div class="rk-card rk-idle rk-reveal"><div class="rk-eyebrow">{ICON_SEARCH}Prêt</div>'
            f'<p class="rk-idle-msg">{escape(message)}</p>{steps_html(-1, IDLE_DETAILS)}'
            '<p class="rk-idle-sub">Réponse tirée uniquement des quatre documents, avec page et extrait cité, '
            'contrôlés automatiquement ; sinon « je ne trouve pas ».</p></div>')


def highlight_numbers(quote: str, answer: str) -> str:
    """Extrait échappé, avec en doré les nombres repris dans la réponse (même règle que le vérificateur)."""
    wanted, parts, last = numbers_in(answer), [], 0
    for m in _NUMBER.finditer(quote):
        if canonical_number(m.group()) in wanted:
            parts += [escape(quote[last:m.start()]), f'<mark class="rk-num">{escape(m.group())}</mark>']
            last = m.end()
    parts.append(escape(quote[last:]))
    return "".join(parts)


def verifier_badges(r: dict) -> str:
    """Badge du vérificateur + raison en clair."""
    last = r["attempts"][-1]["verification"]
    if r["fallback_not_found"]:
        problems = "".join(f"<li>{escape(p)}</li>" for p in last["problems"])
        rejected = escape(r["attempts"][-1]["answer"].get("answer", ""))
        return (f'<span class="rk-badge amber">{ICON_WARN}Rejetée → je ne trouve pas</span>'
                f'<div class="rk-reason">Réponse non étayée après {len(r["attempts"])} tentatives : '
                f'le système préfère ne rien affirmer.<ul>{problems}</ul>'
                f'Réponse proposée puis rejetée : « {rejected} »</div>')
    if not r["found"]:  # « je ne trouve pas » donné par le LLM lui-même
        return ('<span class="rk-badge">' + ICON_WARN + 'Information absente des extraits retrouvés</span>'
                '<div class="rk-reason">Aucun passage ne répond à la question : l\'assistant ne répond pas '
                'plutôt que d\'inventer.</div>')
    scores = last["citation_scores"]
    detail = (f"{len(scores)} extrait(s) retrouvé(s) mot pour mot sur la page citée (score minimal "
              f"{min(scores):.0f}/100, seuil {QUOTE_MIN_SCORE}) ; chaque nombre de la réponse figure dans un extrait cité.")
    retry = " Acceptée à la 2ᵉ tentative." if len(r["attempts"]) > 1 else ""
    return (f'<span class="rk-badge ok">{ICON_CHECK}Citation vérifiée</span>'
            f'<div class="rk-reason">{detail}{retry}</div>')


def citation_card(c: dict, answer: str, i: int) -> str:
    doc, page = c.get("doc", "?"), c.get("page")
    name, desc = DOCS.get(doc, (doc, ""))
    url = pdf_url(doc, page)
    link = (f'<a class="rk-link" href="{escape(url)}" target="_blank" rel="noopener">Ouvrir le PDF à cette page ↗</a>'
            if url else "")
    return (f'<div class="rk-card rk-slide" style="--i:{i}"><div class="rk-cite-head"><div>'
            f'<div class="rk-cite-doc">{ICON_DOC}{escape(name)}</div>'
            f'<div class="rk-cite-sub">Document {escape(doc)} · {escape(desc)}</div></div>'
            f'<div class="rk-page">p. {escape(str(page))}</div></div>'
            f'<div class="rk-quote">« {highlight_numbers(c.get("quote", ""), answer)} »</div>{link}</div>')


def render_result(r: dict, model: str, wall_s: float) -> str:
    answer_cls = "rk-answer-text" + (" notfound" if not r["found"] else "")
    price_in, price_out = prices_for(model)
    cost = (r["prompt_tokens"] * price_in + r["output_tokens"] * price_out) / 1e6
    cache_note = f" (dont {r['cached_calls']} depuis le cache)" if r["cached_calls"] else ""
    meta = (f'<div class="rk-meta"><span>Modèle <b>{escape(model)}</b></span>'
            f'<span>Appels LLM <b>{r["llm_calls"]}</b>{cache_note}</span>'
            f'<span>Tokens <b>{thousands(r["prompt_tokens"])}</b> entrée · '
            f'<b>{thousands(r["output_tokens"])}</b> sortie</span>'
            f'<span>Temps <b>{decimal(wall_s, 1)} s</b> (appel LLM d\'origine : {decimal(r["latency_s"], 1)} s)</span>'
            f'<span>Coût estimé <b>{decimal(cost, 4)} $</b></span></div>')
    retrieved = " · ".join(f"{c['doc']} p.{c['page']}" for c in r["retrieved"])

    html = [f'<div class="rk-card active rk-reveal"><div class="rk-eyebrow">{ICON_CHART}Réponse</div>'
            f'<p class="{answer_cls}">{escape(r["answer"])}</p><div class="rk-badges">{verifier_badges(r)}</div>'
            f'<details class="rk-details"><summary>Passages envoyés au modèle</summary>{escape(retrieved)}</details>'
            f'{meta}</div>']
    if r["citations"]:
        html.append('<h2 class="rk-section rk-reveal">Sources citées</h2><div class="rk-grid">'
                    + "".join(citation_card(c, r["answer"], i) for i, c in enumerate(r["citations"])) + "</div>")
    return "".join(html)


def ask(question: str, model: str, cache_only: bool):
    """Générateur : affiche la frise étape par étape (étapes réelles du pipeline), puis la réponse."""
    question = (question or "").strip()
    if not question:
        yield idle_html("Saisissez d'abord une question, ou choisissez-en une à gauche.")
        return
    try:
        llm = (CacheOnlyLLM if cache_only else LLMClient)(model=model)
    except SystemExit as exc:  # LLMClient refuse de démarrer sans LLM_API_KEY (ex. clone sans .env)
        yield message_card(f"{exc} Sans clé : cocher « Cache seulement » dans « Options avancées » "
                           "(les 20 questions du test y sont).")
        return

    # Le pipeline tourne dans un fil séparé et signale chaque étape dans une file ; on l'affiche au fur et à mesure.
    events, outcome = queue.Queue(), {}

    def work():
        try:
            outcome["result"] = answer_question(question, retriever, llm, mode="improved",
                                                on_step=lambda step, **info: events.put((step, info)))
        except Exception as exc:  # transmis au fil principal ci-dessous
            outcome["error"] = exc
        finally:  # heure de fin mesurée ici : le temps affiché exclut les pauses d'affichage de la frise
            events.put(("done", {"end": time.monotonic()}))

    start = time.monotonic()
    threading.Thread(target=work, daemon=True).start()
    details, shown_at, elapsed = {0: f"{N_PAGES} pages"}, 0.0, 0.0
    while True:
        step, info = events.get()
        if step == "done":
            elapsed = info["end"] - start  # temps réel de traitement
            break
        if step == "retrieved":
            chunks = info["chunks"]
            details[1] = f"{len(chunks)} extraits · {len({(c['doc'], c['page']) for c in chunks})} pages"
        elif step == "generate":
            details[2] = llm.model if info["attempt"] == 1 else "nouvelle tentative"
            details.pop(3, None)
        elif step == "verify":
            details[3] = f"tentative {info['attempt']}"
        time.sleep(max(0.0, MIN_STEP_S - (time.monotonic() - shown_at)))
        yield progress_html(STEP_INDEX[step], details)
        shown_at = time.monotonic()
    time.sleep(max(0.0, MIN_STEP_S - (time.monotonic() - shown_at)))

    error = outcome.get("error")
    if isinstance(error, CacheMiss):
        yield message_card("Réponse absente du cache pour ce modèle (au moins un appel serait nécessaire). "
                           "Décocher « Cache seulement » dans « Options avancées » pour interroger l'API.")
    elif isinstance(error, (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError)):
        yield message_card(f"L'API est indisponible pour le moment ({type(error).__name__}) : réessayer plus tard.")
    elif error:
        raise error
    else:
        yield render_result(outcome["result"], llm.model, elapsed)




# --------------------------------------------------------------------------------------------------
# Onglet Évaluation : lu depuis outputs/ (ou outputs/<modèle>/)
# --------------------------------------------------------------------------------------------------
def eval_dirs() -> list[str]:
    """Dossiers de outputs/ qui contiennent des réponses ou une évaluation, les plus récents d'abord."""
    dirs = [d for d in [OUTPUTS, *sorted(p for p in OUTPUTS.glob("*") if p.is_dir())]
            if any(d.glob("eval_*.csv")) or any(d.glob("answers_*.json"))]
    dirs.sort(key=lambda d: max(f.stat().st_mtime for f in [*d.glob("eval_*.csv"), *d.glob("answers_*.json")]),
              reverse=True)
    return [d.relative_to(ROOT).as_posix() for d in dirs]


def load_eval(folder: Path, mode: str, suffix: str) -> tuple[pd.DataFrame, str] | None:
    """eval_<suffix>.csv (écrit par eval/eval.py) ; à défaut, même calcul à partir de answers_<mode>.json."""
    answers = folder / f"answers_{mode}.json"
    model = json.loads(answers.read_text(encoding="utf-8"))["meta"]["model"] if answers.exists() else "?"
    csv = folder / f"eval_{suffix}.csv"
    if csv.exists():
        return pd.read_csv(csv, encoding="utf-8-sig"), model
    if answers.exists():
        gold = {g["id"]: g for g in json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8"))}
        manual = load_manual(ROOT / "eval" / "manual_review.json")
        return evaluate(answers, mode, gold, {q["id"]: q["question"] for q in QUESTIONS}, manual)
    return None


def as_bool(v) -> bool | None:
    if pd.isna(v):
        return None
    return v if isinstance(v, bool) else str(v).strip().lower() == "true"


def stat_card(label: str, caption: str, before: tuple[int, int] | None, after: tuple[int, int] | None,
              lower_is_better: bool = False) -> str:
    """Chiffre clé : avant -> après, en compteurs animés (ui/effects.js) + barres dorées proportionnelles."""
    def counter(v, cls):
        if v is None:
            return f'<span class="{cls}">–</span>'
        n, total = v
        return (f'<span class="{cls}"><span class="rk-count" data-to="{n}">{n}</span>'
                f'<small>/{total}</small></span>')

    def bar(v, cls):
        width = 0 if not v or not v[1] else round(100 * v[0] / v[1])
        return f'<div class="rk-bar {cls}"><i style="--w:{width}%"></i></div>'

    delta = ""
    if before and after and after[0] != before[0]:
        d = after[0] - before[0]
        good = (d < 0) if lower_is_better else (d > 0)
        delta = f'<span class="rk-delta {"good" if good else "bad"}">{d:+d}</span>'
    return (f'<div class="rk-card navy rk-stat rk-reveal"><div class="label">{label}</div>'
            f'<div class="values">{counter(before, "before")}<span class="arrow">→</span>{counter(after, "after")}{delta}</div>'
            f'<div class="rk-bars">{bar(before, "before")}{bar(after, "after")}</div>'
            f'<div class="caption">{caption}</div></div>')


def render_eval(folder_name: str | None) -> str:
    if not folder_name:
        return ('<div class="rk-card rk-reveal"><p class="rk-empty">Aucune évaluation dans <code>outputs/</code> '
                'pour l\'instant. Pour la produire :<br><code>python -m src.pipeline --mode baseline</code><br>'
                '<code>python -m src.pipeline --mode improved</code><br><code>python eval/eval.py</code><br>'
                'puis « Actualiser ».</p></div>')
    folder = ROOT / folder_name
    runs = {mode: load_eval(folder, mode, suffix) for mode, suffix in (("baseline", "before"), ("improved", "after"))}
    dfs = {m: (v[0] if v else None) for m, v in runs.items()}
    model = next((v[1] for v in runs.values() if v), "?")

    def count(df, col):
        if df is None:
            return None
        vals = [as_bool(v) for v in df[col]]
        return sum(v is True for v in vals), sum(v is not None for v in vals)

    def inventions(df):  # sur le nombre de questions : la barre montre la part de réponses inventées
        return None if df is None else (sum(as_bool(v) is True for v in df["invention"]), len(df))

    b, a = dfs["baseline"], dfs["improved"]
    html = [f'<p class="rk-lead">Dossier <b>{escape(folder_name)}</b> · modèle <b>{escape(model)}</b>. '
            'Avant = recherche + LLM, réponse acceptée telle quelle. Après = même chaîne + vérificateur de '
            'citations (une nouvelle tentative, sinon « je ne trouve pas »). Réponses attendues rédigées à la main ; '
            'scores après relecture manuelle (détail des corrections dans eval_comparison.md).</p>',
            '<div class="rk-stats">',
            stat_card("Bonnes réponses", "réponse complète, ou « je ne trouve pas » quand il le faut",
                      count(b, "correct"), count(a, "correct")),
            stat_card("Bonnes sources", "citation valide sur une page attendue (questions à réponse)",
                      count(b, "good_source"), count(a, "good_source")),
            stat_card("Inventions", "affirmation sans appui dans les documents : objectif 0",
                      inventions(b), inventions(a), lower_is_better=True),
            "</div>"]

    # Tableau de synthèse : mêmes indicateurs que eval/eval.py (summarize)
    sums = {m: summarize(df, model) for m, df in dfs.items() if df is not None}
    keys = list(next(iter(sums.values())).keys()) if sums else []
    rows = "".join(f'<tr><td>{escape(k)}</td><td class="num">{escape(sums.get("baseline", {}).get(k, "–"))}</td>'
                   f'<td class="num">{escape(sums.get("improved", {}).get(k, "–"))}</td></tr>' for k in keys)
    html.append('<h2 class="rk-section">Tableau avant / après</h2>'
                f'<div class="rk-card"><table class="rk-table"><tr><th>Indicateur</th><th>Avant</th><th>Après</th></tr>'
                f'{rows}</table></div>')

    # Détail par question : pastille ✓ (bien) / ✗ (raté) ; colonne « sans invention » pour que ✓ soit toujours le bon cas.
    def pill(v, what: str, invert=False):
        v = as_bool(v)
        if v is None:
            return '<span class="rk-pill na" title="non évalué">–</span>'
        good = (not v) if invert else v
        title = f"{what} : {'oui' if v else 'non'}"
        return (f'<span class="rk-pill {"ok" if good else "ko"}" title="{escape(title)}" '
                f'aria-label="{escape(title)}">{"✓" if good else "✗"}</span>')

    by_q = {m: df.set_index("Q") for m, df in dfs.items() if df is not None}
    lines = []
    for qid in sorted(QUESTION_BY_ID):
        rows = {m: (by_q[m].loc[qid] if m in by_q and qid in by_q[m].index else None) for m in ("baseline", "improved")}
        after = rows["improved"]
        # Bonne réponse ET invention : le sens est juste, mais un fait n'est appuyé par aucun extrait cité (ex. Q19).
        unsupported = after is not None and as_bool(after["correct"]) is True and as_bool(after["invention"]) is True
        tag = ('<span class="rk-tag" title="Réponse juste, mais un fait n\'est appuyé par aucun extrait cité : '
               'compté comme invention.">juste mais non étayé</span>' if unsupported else "")
        cells = [f'<td class="num">Q{qid}</td><td><span title="{escape(QUESTION_BY_ID[qid])}">'
                 f'{escape(SHORT_LABELS[qid])}</span>{tag}</td>']
        for m in ("baseline", "improved"):
            row = rows[m]
            cells.append('<td class="c">–</td><td class="c">–</td>' if row is None else
                         f'<td class="c">{pill(row["correct"], "bonne réponse")}</td>'
                         f'<td class="c">{pill(row["invention"], "invention", invert=True)}</td>')
        cells.append(f"<td>{motif_html(after)}</td>")
        lines.append(f"<tr>{''.join(cells)}</tr>")
    html.append('<h2 class="rk-section">Par question</h2><div class="rk-card"><table class="rk-table rk-qtable">'
                '<colgroup><col style="width:62px"><col style="width:27%"><col span="4" style="width:84px">'
                '<col></colgroup>'
                '<tr><th rowspan="2">Q</th><th rowspan="2">Question</th><th colspan="2" class="c">Avant</th>'
                '<th colspan="2" class="c">Après</th><th rowspan="2">Motif (après) · clic pour le détail</th></tr>'
                '<tr><th class="c">Bonne réponse</th><th class="c">Sans invention</th>'
                '<th class="c">Bonne réponse</th><th class="c">Sans invention</th></tr>'
                f'{"".join(lines)}</table>'
                '<p class="rk-note"><span class="rk-pill ok">✓</span> réussi · <span class="rk-pill ko">✗</span> raté · '
                '<span class="rk-tag">juste mais non étayé</span> le sens de la réponse est juste, mais un fait '
                'n\'est appuyé par aucun extrait cité : compté comme invention (faits non étayés par un extrait = '
                'invention). Survoler un libellé affiche la question complète.</p></div>')
    return "".join(html)


# Noms des critères de eval/eval.py, en clair pour le motif de la relecture manuelle.
CRITERIA_FR = {"correct_not_found": "« je ne trouve pas » correct", "good_source": "bonne source",
               "correct": "bonne réponse", "invention": "invention", "omission": "omission"}


def motif_html(row) -> str:
    """Motif d'échec (mode après) : une ligne de résumé ; le détail complet se déplie au clic."""
    if row is None:
        return ""
    reason = "" if pd.isna(row["raison"]) else str(row["raison"])
    review = "" if pd.isna(row.get("revue_manuelle", "")) else str(row.get("revue_manuelle", ""))
    if not review:  # motif automatique : déjà court
        return f'<span class="rk-motif">{escape(reason)}</span>' if reason else ""
    # « correct : oui → non ; … — commentaire » (eval.py) : changements en résumé, commentaire en détail
    changes, _, comment = review.partition(" — ")
    parts = [p.partition(" : ") for p in changes.split(" ; ")]
    changes = " ; ".join(f"{CRITERIA_FR.get(key, key)} : {value}" for key, _, value in parts)
    detail = escape(comment or review)
    if reason:
        detail += f'<br><span class="rk-motif-auto">Motif automatique avant relecture : {escape(reason)}</span>'
    return (f'<details class="rk-motif-box"><summary>Relecture manuelle : {escape(changes)}</summary>'
            f'<div>{detail}</div></details>')


def refresh_eval():
    dirs = eval_dirs()
    value = dirs[0] if dirs else None
    return gr.Dropdown(choices=dirs, value=value), render_eval(value)


# --------------------------------------------------------------------------------------------------
# Onglet Corpus
# --------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def corpus_stats() -> dict[str, dict]:
    """Nombre de pages et pages en image de chaque PDF (même analyse que scripts/find_image_pages.py)."""
    stats = {}
    for doc_id, (filename, _, expected_pages) in CORPUS.items():
        path = PDF_DIR / filename
        if not path.exists():
            stats[doc_id] = {"pages": expected_pages, "image_pages": [], "partial": [], "missing": True}
            continue
        with pymupdf.open(path) as doc:
            n_pages = len(doc)
        rows = analyse_pdf(path, doc_id)
        stats[doc_id] = {"pages": n_pages, "missing": False,
                         "image_pages": [r for r in rows if r["category"] == 1],
                         "partial": [r for r in rows if r["category"] == 2]}
    return stats


def render_corpus() -> str:
    cards = []
    for i, (doc_id, s) in enumerate(corpus_stats().items()):
        name, desc = DOCS[doc_id]
        local = pdf_url(doc_id)
        links = (f'<a class="rk-link" href="{escape(local)}" target="_blank" rel="noopener">Ouvrir le PDF ↗</a>'
                 if not s["missing"] else '<span class="rk-cite-sub">PDF absent : python scripts/download_pdfs.py</span>')
        links += f'<a class="rk-link" href="{escape(CORPUS[doc_id][1])}" target="_blank" rel="noopener">Source officielle ↗</a>'
        cards.append(f'<div class="rk-card rk-slide" style="--i:{i}"><div class="rk-doc-letter">{doc_id}</div>'
                     f'<div class="rk-doc-name">{escape(name)}</div><div class="rk-doc-desc">{escape(desc)}</div>'
                     f'<div class="rk-doc-figs"><div><span>{s["pages"]}</span>pages</div>'
                     f'<div><span>{len(s["image_pages"])}</span>pages en image</div>'
                     f'<div><span>{len(s["partial"])}</span>avec image non lue</div></div>'
                     f'<div class="rk-doc-links">{links}</div></div>')
    return f'<div class="rk-grid" style="grid-template-columns:repeat(2,1fr)">{"".join(cards)}</div>'


@functools.lru_cache(maxsize=None)
def page_thumbnail(doc_id: str, page: int) -> Image.Image:
    with pymupdf.open(PDF_DIR / CORPUS[doc_id][0]) as doc:
        pix = doc[page - 1].get_pixmap(dpi=60)
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def image_gallery(choice: str) -> list[tuple[Image.Image, str]]:
    doc_id = (choice or "A")[0]
    s = corpus_stats().get(doc_id)
    if not s or s["missing"]:
        return []
    return [(page_thumbnail(doc_id, r["page"]), f"p. {r['page']}" + (f" · {r['known']}" if r["known"] else ""))
            for r in s["image_pages"]]


def image_section(choice: str):
    """Galerie des pages en image ; sans page en image (D), une phrase à la place d'une galerie vide."""
    images = image_gallery(choice)
    s = corpus_stats().get((choice or "A")[0], {})
    if images:
        note = ""
    elif s.get("missing"):
        note = '<div class="rk-card rk-reveal"><p class="rk-empty">PDF absent : python scripts/download_pdfs.py</p></div>'
    else:
        note = ('<div class="rk-card rk-reveal rk-allclear"><p class="rk-empty">'
                f'{ICON_DONE}Aucune page en image : tout le texte est lisible.</p></div>')
    return gr.Gallery(value=images, visible=bool(images)), note


# --------------------------------------------------------------------------------------------------
# Mise en page
# --------------------------------------------------------------------------------------------------
default_model = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
DOC_CHOICES = [f"{d} · {DOCS[d][0]}" for d in DOCS]
HEADER = ('<header class="rk-header"><div class="rk-kicker">Due diligence · analyse de documents financiers</div>'
          '<h1>Assistant de due diligence <em>documentaire</em></h1>'
          '<div class="rk-header-row"><p>Réponses sourcées, vérifiées, sans invention · par <b>Fedi Limem</b></p>'
          f'<div class="rk-facts"><span><b>{len(CORPUS)}</b>documents publics</span>'
          f'<span><b>{N_PAGES}</b>pages indexées sur {sum(s["pages"] for s in corpus_stats().values())}</span>'
          f'<span><b>{len(QUESTIONS)}</b>questions de test</span></div></div></header>')

with gr.Blocks(title="Assistant de due diligence documentaire") as demo:
    gr.HTML(HEADER)
    run_requested = gr.State(False)  # lien direct ?run=1 : poser la question dès l'ouverture

    with gr.Tabs() as tabs:
        with gr.Tab("Assistant", id="assistant"):
            with gr.Row(equal_height=False, elem_classes="rk-layout"):
                # Colonne de gauche : les 20 questions, en cartes regroupées par document.
                with gr.Column(scale=5, min_width=320, elem_classes="rk-left"):
                    gr.HTML('<div class="rk-panel-title">Questions du test</div>'
                            '<p class="rk-panel-hint">Un clic pose la question.</p>')
                    # Sélecteur de document en pastilles (pas d'onglets : Gradio cacherait ceux qui débordent).
                    q_doc = gr.Radio([name for _, name, _ in QUESTION_GROUPS], value=QUESTION_GROUPS[0][1],
                                     show_label=False, container=False, elem_classes="rk-seg")
                    question_cards, question_lists = [], []
                    for doc_id, doc_name, ids in QUESTION_GROUPS:
                        with gr.Column(visible=doc_id == "A", elem_classes="rk-qlist") as qlist:
                            for qid in ids:
                                question_cards.append((qid, gr.Button(
                                    f"Q{qid} · {SHORT_LABELS[qid]}", elem_id=f"rk-q{qid}",
                                    elem_classes="rk-q", variant="secondary", size="md")))
                        question_lists.append(qlist)
                # Colonne de droite : question posée, réponse, citations.
                with gr.Column(scale=8, min_width=480, elem_classes="rk-right"):
                    question = gr.Textbox(label="Question", lines=2, max_lines=5, elem_id="rk-question",
                                          placeholder="Choisir une question à gauche, ou taper la sienne")
                    with gr.Row(equal_height=True):
                        submit = gr.Button("Répondre", variant="primary", size="lg", scale=0, min_width=170)
                        clear = gr.Button("Effacer", variant="secondary", size="lg", scale=0, min_width=130,
                                          elem_id="rk-clear")
                    output = gr.HTML(idle_html())
                    # Sous la réponse : sur un écran de 768 px de haut, la frise et la réponse restent visibles.
                    with gr.Accordion("Options avancées", open=False):
                        with gr.Row():
                            # Le fournisseur (URL, clé) vient de .env : seuls des modèles de ce fournisseur.
                            model = gr.Dropdown(sorted({default_model, "openai/gpt-oss-120b"}),
                                                value=default_model, label="Modèle", allow_custom_value=True)
                            cache_only = gr.Checkbox(value=NO_API_KEY, label="Cache seulement (aucun appel à l'API)")

        with gr.Tab("Évaluation", id="eval"):
            gr.HTML('<h2 class="rk-section">Avant / après le vérificateur de citations</h2>')
            with gr.Row(equal_height=True):
                eval_dir = gr.Dropdown(eval_dirs(), label="Dossier de résultats", scale=4)
                eval_refresh = gr.Button("Actualiser", variant="secondary", scale=0, min_width=150)
            eval_html = gr.HTML()

        with gr.Tab("Corpus", id="corpus"):
            gr.HTML('<h2 class="rk-section">Quatre documents publics</h2>'
                    '<p class="rk-lead">Texte extrait page par page avec PyMuPDF, sans OCR : le contenu des pages '
                    'en image (tableaux scannés, graphiques) est invisible pour l\'assistant.</p>')
            corpus_html = gr.HTML()
            gr.HTML('<h2 class="rk-section">Pages en image, non lues</h2>'
                    '<p class="rk-lead">Images couvrant au moins 30 % de la page, avec moins de 800 caractères '
                    'de texte extractible (détail : outputs/image_pages.md).</p>')
            doc_pick = gr.Radio(DOC_CHOICES, value=DOC_CHOICES[0], label="Document")
            gallery = gr.Gallery(label="Pages en image", columns=5, height="auto", object_fit="contain",
                                 show_label=False)
            gallery_note = gr.HTML()

    # Événements (show_progress="hidden" : la frise remplace l'indicateur de chargement de Gradio)
    q_doc.change(lambda name: [gr.Column(visible=name == n) for _, n, _ in QUESTION_GROUPS], q_doc, question_lists,
                 show_progress="hidden")
    for qid, card in question_cards:  # un clic : la question complète va dans le champ, puis la réponse est lancée
        card.click(lambda text=QUESTION_BY_ID[qid]: text, None, question, show_progress="hidden").then(
            ask, [question, model, cache_only], output, show_progress="hidden")
    submit.click(ask, [question, model, cache_only], output, show_progress="hidden")
    question.submit(ask, [question, model, cache_only], output, show_progress="hidden")
    clear.click(lambda: ("", idle_html()), None, [question, output])
    eval_dir.change(render_eval, eval_dir, eval_html)
    eval_refresh.click(refresh_eval, None, [eval_dir, eval_html])
    doc_pick.change(image_section, doc_pick, [gallery, gallery_note])

    def on_load(request: gr.Request):
        """Liens directs pour la présentation : ?q=11&run=1&cache=1&model=..., ?tab=eval, ?tab=corpus."""
        params = request.query_params if request else {}
        q_param = params.get("q", "")
        qid = int(q_param) if q_param.isdigit() and int(q_param) in QUESTION_BY_ID else None
        return (gr.Tabs(selected=params.get("tab", "assistant")),
                DOC_NAMES[DOC_OF_QUESTION[qid]] if qid else QUESTION_GROUPS[0][1],  # document de la question
                QUESTION_BY_ID[qid] if qid else q_param, params.get("model", default_model),
                params.get("cache") == "1" or NO_API_KEY, params.get("run") == "1")

    def run_if_requested(requested: bool, text: str, model_name: str, cached: bool):
        if requested:
            yield from ask(text, model_name, cached)
        else:  # sans rien renvoyer, Gradio viderait la sortie : on y remet la frise au repos
            yield idle_html()

    demo.load(on_load, None, [tabs, q_doc, question, model, cache_only, run_requested]).then(
        run_if_requested, [run_requested, question, model, cache_only], output, show_progress="hidden")
    # Chargements indépendants : l'onglet Assistant n'attend pas le rendu des autres.
    demo.load(refresh_eval, None, [eval_dir, eval_html])
    demo.load(lambda: (render_corpus(), *image_section(DOC_CHOICES[0])), None, [corpus_html, gallery, gallery_note])

corpus_stats()  # analyse des PDF une seule fois, au démarrage (quelques secondes)


def launch(port: int = 7860, block: bool = True) -> None:
    """Thème, CSS et JS sont passés ici (API Gradio 6) ; data/pdfs est servi pour les liens « #page=N »."""
    demo.launch(server_port=port, prevent_thread_lock=not block, theme=build_theme(), css=CSS, head=HEAD,
                allowed_paths=[str(PDF_DIR)], footer_links=[])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Démo Gradio de l'assistant")
    parser.add_argument("--port", type=int, default=7860)
    launch(parser.parse_args().port)
