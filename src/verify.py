"""Vérificateur de citations : l'amélioration mesurée avant/après.

Le LLM peut (1) citer un extrait qui n'existe pas ou pas à la page indiquée, (2) écrire dans sa réponse
un chiffre qu'aucun extrait cité ne contient. Les deux sont des inventions potentielles.
Ce module contrôle une réponse SANS appeler de LLM (règles déterministes, donc explicables) :

  R1. found=false  -> la réponse doit être exactement « je ne trouve pas », sans citation ;
  R2. found=true   -> au moins une citation ;
  R3. chaque citation : le document et la page existent, et l'extrait figure sur cette page
      (correspondance approximative rapidfuzz >= QUOTE_MIN_SCORE, après normalisation des espaces,
      des mots coupés en fin de ligne et des apostrophes) ;
      et chaque nombre de l'extrait existe tel quel sur la page (un chiffre retouché ne passe pas) ;
  R4. chaque nombre et chaque code (ISIN...) de la réponse apparaît dans au moins un extrait cité valide.
      Exemptés : ceux déjà présents dans la question (« 2024 », « 1er janvier 2025 ») et les renvois
      (« clause 4.2 », « note 3.2 », « p. 16 »), qui ne sont pas des faits.

Usage dans le pipeline (mode improved) : si la vérification échoue, on redemande une réponse au LLM en
lui listant les problèmes ; si elle échoue encore, on répond « je ne trouve pas ».
"""

import json
import re
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from src.textnorm import normalize_for_match

ROOT = Path(__file__).resolve().parent.parent
PAGES_PATH = ROOT / "data" / "pages.jsonl"

NOT_FOUND = "je ne trouve pas"
QUOTE_MIN_SCORE = 90   # /100 : tolère une ponctuation ou un espace différent, pas une phrase réécrite
QUOTE_MIN_CHARS = 8    # un extrait plus court ne prouve rien

# Un nombre : chiffres, éventuellement groupés par des espaces (« 1 049 713 ») et avec décimales (« 43,3 »).
# Rien d'alphanumérique collé avant/après : le « 2 » de « H2S » ou « 011005933 » dans « FR0011005933 »
# ne sont pas des nombres (les codes sont traités à part, en entier).
_NUMBER = re.compile(r"(?<!\w)\d+(?:[   ]\d{3}(?!\d))*(?:[.,]\d+)*(?!\w)")
# Un code : mot mêlant lettres et chiffres, d'au moins 5 caractères (ISIN FR0011005933...).
_CODE = re.compile(r"\b(?=\w*\d)(?=\w*[^\W\d_])\w{5,}\b")
# Renvoi à une clause, une note, une page : ce n'est pas un fait à étayer (« clause 4.2 », « p. 16 »).
_REFERENCE = re.compile(r"\b(?:clauses?|articles?|sections?|notes?|paragraphes?|annexes?|pages?|p\.)\s*"
                        r"\d+(?:\.\d+)*(?:\s*(?:,|et|à)\s*\d+(?:\.\d+)*)*", re.IGNORECASE)


@lru_cache(maxsize=1)
def load_pages() -> dict[tuple[str, int], str]:
    """(doc, page) -> texte normalisé de la page."""
    return {(p["doc"], p["page"]): normalize_for_match(p["text"])
            for p in map(json.loads, PAGES_PATH.open(encoding="utf-8"))}


def canonical_number(raw: str) -> str:
    """« 1 049,7 » -> « 1049,7 » ; « 43.3 » -> « 43,3 » (point -> virgule : la comparaison accepte les deux)."""
    return re.sub(r"[   ]", "", raw).replace(".", ",")


def numbers_in(text: str) -> set[str]:
    return {canonical_number(m) for m in _NUMBER.findall(text)}


def number_pattern(number: str) -> str:
    """Motif regex d'un nombre canonique : un espace est permis entre deux chiffres
    (« 1049,7 » trouve « 1 049,7 ») et « , » accepte aussi « . »."""
    parts = []
    for prev, ch in zip(" " + number, number):
        if ch.isdigit() and prev.isdigit():
            parts.append(r"[   ]?")
        parts.append(r"[.,]" if ch == "," else re.escape(ch))
    return "".join(parts)


def number_is_supported(number: str, text: str) -> bool:
    """Le nombre apparaît-il dans le texte, comme nombre complet ?
    « 1049,7 » est trouvé dans « 1 049,7 M€ » ; « 43 » n'est PAS trouvé dans « 1 043 » ni dans « 43,3 »."""
    pattern = r"(?<!\d)(?<!\d[.,])" + number_pattern(number) + r"(?!\d)(?![.,]\d)"
    return re.search(pattern, text) is not None


def facts_to_check(answer_text: str) -> tuple[set[str], set[str]]:
    """Nombres et codes affirmés par la réponse, renvois (« clause 4.2 ») retirés."""
    text = _REFERENCE.sub(" ", answer_text)
    return numbers_in(text), {c.lower() for c in _CODE.findall(text)}


def quote_score(quote: str, doc: str, page: int) -> float:
    """Score 0-100 de présence de l'extrait sur la page (100 = présent mot pour mot)."""
    page_text = load_pages().get((doc, page))
    if page_text is None:
        return 0.0
    q = normalize_for_match(quote)
    if q in page_text:
        return 100.0
    # partial_ratio : meilleure correspondance de l'extrait avec une sous-chaîne de la page.
    return fuzz.partial_ratio(q, page_text)


def verify(answer: dict, question: str) -> dict:
    """Renvoie {"ok": bool, "problems": [str], "citation_scores": [float], "unsupported_numbers": [str]}."""
    problems = []
    found = answer.get("found")
    text = (answer.get("answer") or "").strip()
    citations = answer.get("citations") or []

    # R1 / R2
    if found is False:
        if text.lower().rstrip(".") != NOT_FOUND:
            problems.append(f"found=false mais la réponse n'est pas exactement « {NOT_FOUND} ».")
        return {"ok": not problems, "problems": problems, "citation_scores": [], "unsupported_numbers": []}
    if found is not True:
        problems.append("Le champ found doit valoir true ou false.")
    if not citations:
        problems.append("found=true mais aucune citation : chaque réponse doit être étayée par un extrait.")

    # R3
    scores, valid_quotes = [], []
    for c in citations:
        doc, page, quote = c.get("doc"), c.get("page"), c.get("quote") or ""
        if (doc, page) not in load_pages():
            problems.append(f"Citation [{doc} p.{page}] : document ou page inexistant.")
            scores.append(0.0)
            continue
        if len(quote.strip()) < QUOTE_MIN_CHARS:
            problems.append(f"Citation [{doc} p.{page}] : extrait trop court pour être une preuve.")
            scores.append(0.0)
            continue
        score = quote_score(quote, doc, page)
        scores.append(round(score, 1))
        # La correspondance approximative tolère un chiffre modifié (« 105,3 » au lieu de « 101,2 » : score ~97).
        # Donc en plus : chaque nombre de l'extrait doit exister tel quel sur la page.
        altered = sorted(n for n in numbers_in(quote) if not number_is_supported(n, load_pages()[(doc, page)]))
        if score < QUOTE_MIN_SCORE:
            problems.append(f"Citation [{doc} p.{page}] : l'extrait « {quote[:80]}… » ne figure pas mot pour "
                            f"mot sur cette page (score {score:.0f}/100). Recopier l'extrait exact, ou corriger la page.")
        elif altered:
            problems.append(f"Citation [{doc} p.{page}] : les nombres {altered} de l'extrait ne figurent pas "
                            "sur cette page. Recopier l'extrait exact.")
        else:
            valid_quotes.append(quote)

    # R4 : seuls les extraits validés en R3 peuvent étayer un nombre ou un code.
    quotes_text = normalize_for_match(" ".join(valid_quotes))
    numbers, codes = facts_to_check(text)
    q_numbers, q_codes = facts_to_check(question)  # ce qui vient de la question n'est pas un fait nouveau
    unsupported = sorted(n for n in numbers - q_numbers if not number_is_supported(n, quotes_text))
    unsupported += sorted(c for c in codes - q_codes if c not in quotes_text)
    for n in unsupported:
        problems.append(f"« {n} » figure dans la réponse mais dans aucun extrait cité valide : "
                        "le retirer, ou ajouter la citation exacte qui le contient.")

    return {"ok": not problems, "problems": problems, "citation_scores": scores, "unsupported_numbers": unsupported}
