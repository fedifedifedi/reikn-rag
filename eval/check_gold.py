"""Contrôle de cohérence du gold : chaque extrait de preuve doit exister mot pour mot
(après normalisation : espaces, mots coupés en fin de ligne, apostrophes) sur la page indiquée,
et cette page doit faire partie des pages acceptées.

Usage : python -m eval.check_gold
"""

import json
from pathlib import Path

from src.textnorm import normalize_for_match

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    pages = {(p["doc"], p["page"]): normalize_for_match(p["text"])
             for p in map(json.loads, (ROOT / "data" / "pages.jsonl").open(encoding="utf-8"))}
    gold = json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8"))
    questions = {q["id"] for q in json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))}

    errors = 0
    assert {g["id"] for g in gold} == questions, "le gold ne couvre pas exactement les 20 questions"
    for g in gold:
        assert g["type"] in {"found", "not_found", "unspecified"}, g["id"]
        for ev in g["evidence"]:
            ok_text = normalize_for_match(ev["quote"]) in pages.get((ev["doc"], ev["page"]), "")
            ok_page = ev["page"] in g["pages"]
            status = "OK" if ok_text and ok_page else "ERREUR"
            errors += status == "ERREUR"
            print(f"Q{g['id']:>2} {ev['doc']} p{ev['page']:<3} {status}"
                  f"{'' if ok_text else ' (extrait introuvable)'}{'' if ok_page else ' (page non acceptée)'}")
        if g["type"] != "not_found" and not g["evidence"]:
            print(f"Q{g['id']:>2} ERREUR : aucune preuve"); errors += 1
    print(f"\n{errors} erreur(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
