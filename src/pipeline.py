"""Pipeline complet : question -> recherche -> génération -> (vérification) -> réponse sourcée.

Usage :
  python -m src.pipeline --mode baseline     # recherche + LLM, réponse acceptée telle quelle
  python -m src.pipeline --mode improved     # + vérificateur de citations, 1 nouvelle tentative, sinon « je ne trouve pas »
  python -m src.pipeline --mode improved --questions 5,11,17   # sous-ensemble
  python -m src.pipeline --mode improved --out outputs/groq --publish   # série de référence (+ ANSWERS.md)

Sorties : <out>/answers_<mode>.json et <out>/answers_<mode>.md (out = outputs par défaut) ;
avec --publish (mode improved), les réponses sont aussi copiées dans ANSWERS.md à la racine.

Les deux modes utilisent la même recherche et le même premier prompt : seule la vérification diffère,
donc l'écart avant/après mesure l'effet du vérificateur et rien d'autre. Comme les réponses LLM sont
en cache (src/llm.py), le premier appel du mode improved réutilise celui du mode baseline.
"""

import argparse
import json
import time
from collections.abc import Callable
from pathlib import Path

from src.generate import build_messages, generate, retry_messages
from src.llm import LLMClient
from src.retrieve import TOP_K, Retriever
from src.verify import NOT_FOUND, verify

ROOT = Path(__file__).resolve().parent.parent
MAX_ATTEMPTS = 2  # mode improved : 1 réponse + 1 nouvelle tentative après rejet


def answer_question(question: str, retriever: Retriever, llm: LLMClient, mode: str,
                    on_step: Callable[..., None] | None = None, top_k: int = TOP_K) -> dict:
    """on_step (facultatif) est appelé à chaque étape : "search", "retrieved" (chunks=...),
    "generate" (attempt=n), "verify" (attempt=n). Sert à la démo pour afficher la progression réelle.
    top_k : nombre d'extraits envoyés au LLM (à réduire pour un quota de tokens serré, dans les deux modes)."""
    notify = on_step or (lambda step, **info: None)
    notify("search")
    chunks = retriever.search(question, k=top_k)
    notify("retrieved", chunks=chunks)
    messages = build_messages(question, chunks)
    attempts, usages = [], []

    for attempt in range(1, MAX_ATTEMPTS + 1):
        notify("generate", attempt=attempt)
        answer, usage = generate(llm, messages)
        usages.append(usage)
        notify("verify", attempt=attempt)
        check = verify(answer, question)
        attempts.append({"answer": answer, "verification": check})
        if mode == "baseline" or check["ok"]:
            break
        if attempt < MAX_ATTEMPTS:
            messages = retry_messages(messages, answer, check["problems"])

    final = attempts[-1]["answer"]
    fallback = mode == "improved" and not attempts[-1]["verification"]["ok"]
    if fallback:  # réponse non étayée après la nouvelle tentative : on préfère ne rien affirmer
        final = {"answer": NOT_FOUND, "found": False, "citations": []}

    return {
        "answer": final.get("answer", ""),
        "found": final.get("found"),
        "citations": final.get("citations", []),
        "verified": attempts[-1]["verification"]["ok"],
        "fallback_not_found": fallback,
        "attempts": attempts,  # historique complet (réponses rejetées incluses), pour l'analyse
        "retrieved": [{"id": c["id"], "doc": c["doc"], "page": c["page"]} for c in chunks],
        "llm_calls": len(usages),
        "prompt_tokens": sum(u["prompt_tokens"] or 0 for u in usages),
        "completion_tokens": sum(u["completion_tokens"] or 0 for u in usages),
        "output_tokens": sum(u["output_tokens"] or 0 for u in usages),  # réflexion comprise : base du coût
        "cached_calls": sum(bool(u["cached"]) for u in usages),
        "latency_s": round(sum(u["latency_s"] or 0 for u in usages), 2),  # latence LLM d'origine (même si cache)
    }


def to_markdown(results: list[dict], mode: str) -> str:
    lines = [f"# Réponses ({mode})\n",
             "Pages = numéros de page du fichier PDF (1-indexés). A = BIOSYNEX, B = FREELANCE.COM, "
             "C = Spineway, D = NDA European IP Helpdesk.\n"]
    for r in results:
        lines.append(f"## Q{r['id']}. {r['question']}\n")
        lines.append(f"**Réponse :** {r['answer']}\n")
        for c in r["citations"]:
            lines.append(f"- **[{c['doc']}, p. {c['page']}]** « {c['quote']} »")
        if r["fallback_not_found"]:
            lines.append("\n_Réponse rejetée deux fois par le vérificateur de citations, remplacée par « je ne trouve pas »._")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["baseline", "improved"], required=True)
    parser.add_argument("--questions", help="ids séparés par des virgules (défaut : toutes)")
    parser.add_argument("--model", help="modèle LLM (défaut : LLM_MODEL du .env)")
    parser.add_argument("--out", default="outputs", help="dossier de sortie (ex. outputs/groq)")
    parser.add_argument("--top-k", type=int, default=TOP_K,
                        help=f"extraits envoyés au LLM (défaut {TOP_K}) ; même valeur pour baseline et improved")
    parser.add_argument("--publish", action="store_true",
                        help="mode improved : copier aussi les réponses dans ANSWERS.md à la racine (rendu final)")
    args = parser.parse_args()
    out_dir = ROOT / args.out

    questions = json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))
    if args.questions:
        wanted = {int(x) for x in args.questions.split(",")}
        questions = [q for q in questions if q["id"] in wanted]

    retriever, llm = Retriever(), LLMClient(model=args.model)
    print(f"Mode {args.mode} | modèle {llm.model} | {len(retriever.chunks)} chunks | top-{args.top_k}")

    results, start = [], time.monotonic()
    for q in questions:
        r = {"id": q["id"], "question": q["question"],
             **answer_question(q["question"], retriever, llm, args.mode, top_k=args.top_k)}
        results.append(r)
        status = "vérifiée" if r["verified"] else ("REJETÉE -> je ne trouve pas" if r["fallback_not_found"] else "non vérifiée")
        print(f"Q{q['id']:>2} [{r['llm_calls']} appel(s), {status}] {r['answer'][:110]}")

    out_dir.mkdir(parents=True, exist_ok=True)
    meta = {"mode": args.mode, "model": llm.model, "top_k": args.top_k, "n_chunks": len(retriever.chunks)}
    (out_dir / f"answers_{args.mode}.json").write_text(
        json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    md = to_markdown(results, f"{args.mode}, {llm.model}")
    (out_dir / f"answers_{args.mode}.md").write_text(md, encoding="utf-8")
    if args.publish and args.mode == "improved" and not args.questions:
        (ROOT / "ANSWERS.md").write_text(md, encoding="utf-8")
    print(f"\n{len(results)} réponses en {time.monotonic() - start:.0f} s -> {args.out}/answers_{args.mode}.json")


if __name__ == "__main__":
    main()
