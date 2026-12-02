"""Rappel@k du retrieval, sans LLM : la bonne page (pages acceptées du gold) figure-t-elle
parmi les k premiers chunks renvoyés ?

On compare BM25 seul, embeddings seuls, hybride (RRF), avec / sans filtre par document,
et avec / sans en-tête de document dans le texte indexé.
Questions évaluées : celles du gold qui ont une page de référence (found + unspecified) ;
les questions « not_found » (Q5, Q17) n'ont pas de bonne page et sont exclues.

Usage : python -m eval.retrieval_recall
Sortie : outputs/retrieval_recall.md
"""

import json
from pathlib import Path

import pandas as pd

from src.retrieve import Retriever, detect_doc

ROOT = Path(__file__).resolve().parent.parent
KS = [1, 3, 5, 8, 10]
NOT_RETRIEVED = 999


def first_hit_rank(retriever: Retriever, ranking: list[int], doc: str, pages: set[int]) -> int:
    """Rang (1-indexé) du premier chunk issu d'une page acceptée, sinon NOT_RETRIEVED."""
    for rank, idx in enumerate(ranking, start=1):
        c = retriever.chunks[idx]
        if c["doc"] == doc and c["page"] in pages:
            return rank
    return NOT_RETRIEVED


def main() -> None:
    questions = {q["id"]: q["question"] for q in json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))}
    gold = [g for g in json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8")) if g["pages"]]

    configs = [  # (nom affiché, avec en-tête, méthode, filtre doc)
        ("BM25", True, "bm25", False),
        ("Embeddings", True, "embeddings", False),
        ("Hybride RRF", True, "hybrid", False),
        ("Hybride RRF + filtre doc", True, "hybrid", True),
        ("Hybride RRF + top-2 BM25 garanti (retenu)", True, "hybrid_bm25_first", False),
        ("BM25 (sans en-tête)", False, "bm25", False),
        ("Embeddings (sans en-tête)", False, "embeddings", False),
        ("Hybride RRF (sans en-tête)", False, "hybrid", False),
    ]
    retrievers = {True: Retriever(use_header=True), False: Retriever(use_header=False)}
    print(f"{len(retrievers[True].chunks)} chunks indexés, {len(gold)} questions évaluées")

    ranks = {}  # config -> {qid: rang}
    for name, header, method, use_filter in configs:
        r = retrievers[header]
        ranker = {"bm25": r.rank_bm25, "embeddings": r.rank_embeddings, "hybrid": r.rank_hybrid,
                  "hybrid_bm25_first": r.rank_hybrid_bm25_first}[method]
        ranks[name] = {}
        for g in gold:
            q = questions[g["id"]]
            ranking = ranker(q, detect_doc(q) if use_filter else None)
            ranks[name][g["id"]] = first_hit_rank(r, ranking, g["doc"], set(g["pages"]))

    summary = pd.DataFrame(
        {f"R@{k}": [sum(rk <= k for rk in ranks[name].values()) / len(gold) for name, *_ in configs] for k in KS},
        index=[name for name, *_ in configs],
    )
    summary["MRR"] = [sum(1 / rk for rk in ranks[name].values() if rk != NOT_RETRIEVED) / len(gold) for name, *_ in configs]
    summary_md = summary.map(lambda v: f"{v:.0%}").to_markdown()

    detail = pd.DataFrame(ranks).rename(index=lambda i: f"Q{i}")
    detail = detail.map(lambda v: "–" if v == NOT_RETRIEVED else v)
    detail_md = detail.to_markdown()

    out = ("# Rappel@k du retrieval (sans LLM)\n\n"
           f"{len(gold)} questions avec page de référence (Q5 et Q17, « je ne trouve pas », exclues). "
           "R@k = part des questions dont une page acceptée est dans les k premiers chunks. "
           "MRR = moyenne de 1/rang du premier bon chunk.\n\n"
           f"{summary_md}\n\n## Rang du premier bon chunk par question (– = absent du top 50)\n\n{detail_md}\n")
    (ROOT / "outputs" / "retrieval_recall.md").write_text(out, encoding="utf-8")
    print(summary_md)
    print()
    print(detail_md)


if __name__ == "__main__":
    main()
