"""Contrôle de cohérence du gold :
  1. chaque extrait de preuve existe mot pour mot (après normalisation : espaces, mots coupés en fin de
     ligne, apostrophes) sur la page indiquée, et cette page fait partie des pages acceptées ;
  2. chaque nombre et chaque code de la réponse attendue figure dans un extrait de preuve du gold
     (même règle que le vérificateur, R4 de src/verify.py : sauf ceux déjà présents dans la question
     et les renvois du type « clause 4.2 »). Le gold s'impose ainsi la règle qu'il fait respecter.

Usage : python -m eval.check_gold
"""

import json
from pathlib import Path

from src.textnorm import normalize_for_match
from src.verify import facts_to_check, number_is_supported

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    pages = {(p["doc"], p["page"]): normalize_for_match(p["text"])
             for p in map(json.loads, (ROOT / "data" / "pages.jsonl").open(encoding="utf-8"))}
    gold = json.loads((ROOT / "eval" / "gold.json").read_text(encoding="utf-8"))
    questions = {q["id"]: q["question"] for q in json.loads((ROOT / "questions.json").read_text(encoding="utf-8"))}

    errors = 0
    assert {g["id"] for g in gold} == set(questions), "le gold ne couvre pas exactement les 20 questions"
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

        # 2. Chiffres et codes de la réponse attendue -> présents dans les extraits de preuve
        if g["type"] != "not_found":
            proofs = normalize_for_match(" ".join(ev["quote"] for ev in g["evidence"]))
            numbers, codes = facts_to_check(g["expected_answer"])
            q_numbers, q_codes = facts_to_check(questions[g["id"]])
            missing = sorted(n for n in numbers - q_numbers if not number_is_supported(n, proofs))
            missing += sorted(c for c in codes - q_codes if c not in proofs)
            for n in missing:
                print(f"Q{g['id']:>2} ERREUR : « {n} » est dans la réponse attendue mais dans aucun extrait de preuve")
            errors += len(missing)
    print(f"\n{errors} erreur(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
