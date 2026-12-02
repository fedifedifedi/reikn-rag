"""Évaluation des réponses contre eval/gold.json (rempli à la main).

Usage : python eval/eval.py        (ou python -m eval.eval)
Entrées : outputs/answers_baseline.json, outputs/answers_improved.json (ceux qui existent)
Sorties : outputs/eval_before.md/.csv (baseline), outputs/eval_after.md/.csv (improved),
          outputs/eval_comparison.md (tableau avant/après + coût)

Critères, par question :
  - bonne réponse : questions « found » / « unspecified » -> found=true ET tous les faits clés du gold
    présents dans la réponse (un groupe = des variantes acceptées, ex. « 101,2 » ou « 101 167 ») ;
    questions « not_found » -> found=false.
  - bonne source : au moins une citation sur une page acceptée du gold, dont l'extrait existe
    réellement sur cette page (score >= 90, même contrôle que src/verify.py).
  - invention : réponse affirmative alors que le gold dit « absent » (Q5, Q17), OU réponse affirmative
    non étayée : extrait cité introuvable sur sa page, ou nombre de la réponse absent des extraits cités.
  - « je ne trouve pas » correct : gold « not_found » et found=false.
  - omission : gold « found »/« unspecified » mais le système répond « je ne trouve pas ».

Limite assumée : la détection d'invention réutilise les règles du vérificateur ; une invention qui
passerait ces règles (ex. citer un droit applicable inventé sans chiffre) n'est vue que par la relecture.
Pour corriger un jugement automatique après relecture, créer eval/manual_review.json :
  {"improved": {"20": {"correct": false, "invention": true, "comment": "cite un droit inventé"}}}
"""

import json
import os
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # permet « python eval/eval.py » depuis la racine

from src.textnorm import normalize_for_match, strip_accents  # noqa: E402
from src.verify import QUOTE_MIN_SCORE, canonical_number, number_pattern, quote_score, verify  # noqa: E402

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")
OUT_DIR = ROOT / "outputs"
MODES = {"baseline": "before", "improved": "after"}

# Prix par million de tokens (USD) pour estimer le coût hors offre gratuite.
# Défaut : tarif de lancement de Gemini 3.8 Flash (jusqu'au 31/12/2026) ; à adapter dans .env si le modèle change.
PRICE_IN = float(os.getenv("LLM_PRICE_INPUT_PER_M", "0.75"))
PRICE_OUT = float(os.getenv("LLM_PRICE_OUTPUT_PER_M", "3.75"))


def norm(text: str) -> str:
    return strip_accents(normalize_for_match(text))


def term_present(term: str, a: str) -> bool:
    """Terme du gold présent dans la réponse normalisée a ?
    Terme numérique -> comparaison de nombres (« 1 049,7 » = « 1049,7 », mais « 22 » ≠ « 2022 ») ;
    terme textuel -> début de mot (« restitu » trouve « restituer ») ; mot de <= 3 lettres -> mot entier."""
    t = norm(term)
    if re.fullmatch(r"[\d .,]+", t):
        # bord gauche strict, bord droit tolérant : « 4 522 820 » est trouvé dans « 4 522 820,32 € »
        return re.search(r"(?<!\d)(?<!\d[.,])" + number_pattern(canonical_number(t)) + r"(?!\d)", a) is not None
    return re.search(rf"(?<!\w){re.escape(t)}" + (r"(?!\w)" if len(t) <= 3 else ""), a) is not None


def fact_present(alternatives: list, answer: str) -> bool:
    """Un fait clé est présent si l'une de ses variantes figure dans la réponse.
    Une variante est un terme, ou une liste de termes TOUS requis
    (ex. Europe : « 5,3 » OU [« 3 122 » ET « 2 182 »])."""
    a = norm(answer)
    return any(all(term_present(t, a) for t in (alt if isinstance(alt, list) else [alt])) for alt in alternatives)


def judge(result: dict, gold: dict, question: str) -> dict:
    found = result["found"] is True
    citations = result["citations"]
    ok_citations = [c for c in citations
                    if c.get("doc") and c.get("page") and quote_score(c.get("quote", ""), c["doc"], c["page"]) >= QUOTE_MIN_SCORE]
    check = verify(result, question)

    if gold["type"] == "not_found":
        correct = not found
        good_source = None  # sans objet
    else:
        missing = [alts[0] for alts in gold["key_facts"] if not fact_present(alts, result["answer"])]
        correct = found and not missing
        good_source = any(c["doc"] == gold["doc"] and c["page"] in gold["pages"] for c in ok_citations)

    invention_absent = gold["type"] == "not_found" and found
    unsupported = found and not check["ok"]
    return {
        "correct": correct,
        "good_source": good_source,
        "invention": invention_absent or unsupported,
        "invention_reason": ("réponse alors que l'info est absente" if invention_absent else
                             "; ".join(check["problems"]) if unsupported else ""),
        "correct_not_found": gold["type"] == "not_found" and not found,
        "omission": gold["type"] != "not_found" and not found,
        "missing_facts": "" if gold["type"] == "not_found" else ", ".join(
            alts[0] for alts in gold["key_facts"] if not fact_present(alts, result["answer"])),
    }


def evaluate(mode: str, gold: dict[int, dict], questions: dict[int, str], manual: dict) -> pd.DataFrame | None:
    path = OUT_DIR / f"answers_{mode}.json"
    if not path.exists():
        print(f"(absent : {path.relative_to(ROOT)} — lancer python -m src.pipeline --mode {mode})")
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = []
    for r in data["results"]:
        g = gold[r["id"]]
        verdict = judge(r, g, questions[r["id"]])
        override = manual.get(mode, {}).get(str(r["id"]), {})
        verdict.update({k: v for k, v in override.items() if k in verdict})
        rows.append({"Q": r["id"], "type_gold": g["type"], "found": r["found"], **verdict,
                     "revue_manuelle": override.get("comment", ""),
                     "pages_citées": " ".join(f"{c['doc']}{c['page']}" for c in r["citations"]),
                     "appels_llm": r["llm_calls"], "rejet_vérificateur": r.get("fallback_not_found", False),
                     "tokens_in": r["prompt_tokens"], "tokens_out": r.get("output_tokens", r["completion_tokens"]),
                     "latence_s": r["latency_s"], "réponse": r["answer"]})
    return pd.DataFrame(rows)


def summarize(df: pd.DataFrame) -> dict:
    n_source = df["good_source"].notna().sum()
    cost = (df["tokens_in"] * PRICE_IN + df["tokens_out"] * PRICE_OUT) / 1e6
    return {
        "Bonnes réponses": f"{df['correct'].sum()} / {len(df)}",
        "Bonnes sources": f"{int(df['good_source'].fillna(False).sum())} / {n_source}",
        "Inventions": f"{df['invention'].sum()}",
        "« Je ne trouve pas » corrects": f"{df['correct_not_found'].sum()} / {(df['type_gold'] == 'not_found').sum()}",
        "Omissions (je ne trouve pas à tort)": f"{df['omission'].sum()}",
        "Appels LLM / question": f"{df['appels_llm'].mean():.2f}",
        "Tokens entrée / question": f"{df['tokens_in'].mean():.0f}",
        "Tokens sortie / question": f"{df['tokens_out'].mean():.0f}",
        "Latence LLM / question (s)": f"{df['latence_s'].mean():.1f}",
        "Coût estimé / question (USD)": f"{cost.mean():.5f}",
    }


def to_markdown(mode: str, df: pd.DataFrame) -> str:
    summary = pd.Series(summarize(df), name=mode).to_frame().to_markdown()
    detail = df.drop(columns=["tokens_in", "tokens_out", "latence_s"]).copy()
    detail["réponse"] = detail["réponse"].str.slice(0, 120)
    for col in ("correct", "good_source", "invention", "correct_not_found", "omission"):
        detail[col] = detail[col].map({True: "oui", False: "non", None: "–"})
    return (f"# Évaluation — mode {mode}\n\n{summary}\n\n"
            f"Coût estimé au tarif payant : {PRICE_IN} $ / M tokens en entrée, {PRICE_OUT} $ / M en sortie.\n\n"
            f"## Détail par question\n\n{detail.to_markdown(index=False)}\n")


def main() -> None:
    gold = {g["id"]: g for g in json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8"))}
    questions = {q["id"]: q["question"] for q in json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))}
    manual_path = ROOT / "eval" / "manual_review.json"
    manual = json.loads(manual_path.read_text(encoding="utf-8")) if manual_path.exists() else {}

    summaries = {}
    for mode, suffix in MODES.items():
        df = evaluate(mode, gold, questions, manual)
        if df is None:
            continue
        (OUT_DIR / f"eval_{suffix}.md").write_text(to_markdown(mode, df), encoding="utf-8")
        df.to_csv(OUT_DIR / f"eval_{suffix}.csv", index=False, encoding="utf-8-sig")  # BOM : lisible dans Excel
        summaries[f"{mode} ({suffix})"] = summarize(df)
        print(f"{mode}: outputs/eval_{suffix}.md, outputs/eval_{suffix}.csv")

    if summaries:
        table = pd.DataFrame(summaries).to_markdown()
        (OUT_DIR / "eval_comparison.md").write_text(
            "# Comparaison avant / après (vérificateur de citations)\n\n" + table + "\n", encoding="utf-8")
        print("\n" + table)


if __name__ == "__main__":
    main()
