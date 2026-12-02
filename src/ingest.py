"""Ingestion : extrait le texte des PDF page par page vers data/pages.jsonl.

Usage : python -m src.ingest

Une ligne JSON par page : {"doc": "A", "page": 12, "n_chars": 1834, "text": "..."}
  - doc  : identifiant du document (A, B, C, D), dérivé du préfixe du nom de fichier ;
  - page : numéro de page du FICHIER PDF, 1-indexé (c'est ce que l'énoncé demande de citer,
           pas le numéro imprimé en pied de page, qui diffère souvent, ex. doc B) ;
  - text : texte brut de la page.

Choix : on garde ici l'unité « page » sans découpage. Le découpage en chunks
(pour les pages longues) sera fait à l'indexation, en conservant (doc, page),
pour pouvoir changer de stratégie de chunking sans ré-extraire les PDF.
"""

import json
import re
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "data" / "pdfs"
OUT_PATH = ROOT / "data" / "pages.jsonl"


def clean_text(text: str) -> str:
    """Nettoyage minimal, sans toucher au contenu (les citations doivent rester vérifiables mot pour mot)."""
    text = text.replace(" ", " ").replace(" ", " ")  # espaces insécables -> espaces
    text = re.sub(r"[ \t]+", " ", text)  # espaces multiples
    text = re.sub(r" *\n *", "\n", text)  # espaces en début/fin de ligne
    text = re.sub(r"\n{3,}", "\n\n", text)  # lignes vides multiples
    return text.strip()


def extract_pdf(path: Path, doc_id: str) -> list[dict]:
    pages = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc, start=1):
            # sort=True : réordonne les blocs de haut en bas puis de gauche à droite,
            # ce qui garde les lignes des tableaux financiers dans le bon ordre.
            text = clean_text(page.get_text("text", sort=True))
            pages.append({"doc": doc_id, "page": i, "n_chars": len(text), "text": text})
    return pages


def main() -> None:
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    if not pdfs:
        raise SystemExit("Aucun PDF dans data/pdfs/ : lancer d'abord python scripts/download_pdfs.py")

    all_pages = []
    for path in pdfs:
        doc_id = path.name.split("_", 1)[0]  # "A_biosynex_..." -> "A"
        pages = extract_pdf(path, doc_id)
        empty = sum(1 for p in pages if p["n_chars"] < 50)
        print(f"[{doc_id}] {path.name} : {len(pages)} pages, "
              f"{sum(p['n_chars'] for p in pages):,} caractères, {empty} page(s) quasi vide(s)")
        all_pages.extend(pages)

    with OUT_PATH.open("w", encoding="utf-8") as f:
        for p in all_pages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"\n{len(all_pages)} pages écrites dans {OUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
