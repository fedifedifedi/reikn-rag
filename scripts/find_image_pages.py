"""Repère les pages dont une partie du contenu est une image (tableaux scannés, graphiques) :
ce contenu est invisible pour le pipeline, qui n'extrait que le texte (pas d'OCR).

Usage : python scripts/find_image_pages.py
Sortie : outputs/image_pages.md

Méthode (PyMuPDF, sans OCR) :
  - on ignore les images répétées sur >= REPEATED_MIN_PAGES pages (logos, fonds de page) ;
  - une image est « significative » si elle couvre >= MIN_IMAGE_SHARE de la page ;
  - elle est « non extractible » si presque aucun texte ne se trouve dans son cadre
    (< MAX_TEXT_IN_IMAGE caractères) : son contenu n'existe que sous forme de pixels.
    Sinon c'est une image de fond sous du texte, qui reste lisible ;
  - deux catégories :
      1. page en image : images non extractibles couvrant >= FULL_PAGE_SHARE de la page
         et peu de texte (< FULL_PAGE_MAX_CHARS) ;
      2. image dans une page de texte : au moins une image significative non extractible.
Limite : sans OCR, on ne distingue pas un tableau d'un graphique ou d'une photo.
"""

import collections
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "data" / "pdfs"
OUT_PATH = ROOT / "outputs" / "image_pages.md"

REPEATED_MIN_PAGES = 5
MIN_IMAGE_SHARE = 0.03
MAX_TEXT_IN_IMAGE = 20
FULL_PAGE_SHARE = 0.30
FULL_PAGE_MAX_CHARS = 800

# Contenu vérifié à la main (PDF ouvert) : toutes les pages en image (catégorie 1), et quelques pages de
# texte dont l'image contient des chiffres utiles aux questions.
KNOWN = {("A", 1): "couverture", ("A", 5): "bilan consolidé", ("A", 6): "compte de résultat et flux consolidés",
         ("A", 35): "bilan consolidé", ("A", 36): "compte de résultat et flux consolidés",
         ("A", 58): "chiffre d'affaires par zone", ("A", 62): "bilan social (actif)", ("A", 63): "bilan social (passif)",
         ("A", 64): "compte de résultat social", ("A", 75): "annexe sociale : honoraires, immobilisations",
         ("A", 80): "annexe sociale : R&D, fonds commercial, produits à recevoir",
         ("B", 1): "couverture", ("B", 60): "liste des filiales (sans montants)",
         ("B", 63): "comptes sociaux résumés de FREELANCE.COM SA", ("B", 66): "chiffres clés consolidés (CA, EBITDA)",
         ("C", 2): "bilan consolidé", ("C", 3): "compte de résultat consolidé",
         ("C", 4): "variation des capitaux propres consolidés", ("C", 21): "annexe : immobilisations",
         ("C", 23): "annexe : autres créances, trésorerie, provisions", ("C", 25): "annexe : passifs circulants",
         ("C", 27): "annexe : résultat financier et exceptionnel"}
# Pages en image (catégorie 1) qui ne sont pas des tableaux financiers : couvertures, liste des filiales.
NOT_FINANCIAL_TABLE = {("A", 1), ("B", 1), ("B", 60)}


def analyse_pdf(path: Path, doc_id: str) -> list[dict]:
    rows = []
    with pymupdf.open(path) as doc:
        infos = [page.get_image_info(xrefs=True) for page in doc]
        uses = collections.Counter(info["xref"] for page_infos in infos for info in {i["xref"]: i for i in page_infos}.values())
        for page_no, (page, page_infos) in enumerate(zip(doc, infos), start=1):
            area = abs(page.rect)
            n_chars = len(page.get_text().strip())
            opaque = []  # parts de page des images significatives non extractibles
            for info in page_infos:
                if uses[info["xref"]] >= REPEATED_MIN_PAGES:
                    continue
                bbox = pymupdf.Rect(info["bbox"]) & page.rect
                share = abs(bbox) / area
                if share >= MIN_IMAGE_SHARE and len(page.get_textbox(bbox).strip()) < MAX_TEXT_IN_IMAGE:
                    opaque.append(share)
            if not opaque:
                continue
            full = sum(opaque) >= FULL_PAGE_SHARE and n_chars < FULL_PAGE_MAX_CHARS
            rows.append({"doc": doc_id, "page": page_no, "category": 1 if full else 2, "n_images": len(opaque),
                         "image_share": min(sum(opaque), 1.0), "n_chars": n_chars,
                         "known": KNOWN.get((doc_id, page_no), "")})
    return rows


def main() -> None:
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    if not pdfs:
        raise SystemExit("Aucun PDF dans data/pdfs/ : lancer d'abord python scripts/download_pdfs.py")
    rows, totals = [], {}
    for path in pdfs:
        doc_id = path.name.split("_", 1)[0]
        doc_rows = analyse_pdf(path, doc_id)
        with pymupdf.open(path) as doc:
            totals[doc_id] = len(doc)
        rows.extend(doc_rows)

    def table(category: int) -> str:
        lines = ["| Doc | Page | Images | Part de la page | Caractères de texte | Contenu (vérifié à la main) |",
                 "|---|---|---|---|---|---|"]
        for r in rows:
            if r["category"] == category:
                lines.append(f"| {r['doc']} | {r['page']} | {r['n_images']} | {r['image_share']:.0%} | "
                             f"{r['n_chars']} | {r['known']} |")
        return "\n".join(lines)

    summary = ["| Doc | Pages | Pages en image | dont tableaux financiers (vérifié à la main) | "
               "Pages de texte avec image non extractible |", "|---|---|---|---|---|"]
    for doc_id, n_pages in totals.items():
        c1 = [r for r in rows if r["doc"] == doc_id and r["category"] == 1]
        tables = [r["page"] for r in c1 if (doc_id, r["page"]) not in NOT_FINANCIAL_TABLE]
        c2 = sum(r["doc"] == doc_id and r["category"] == 2 for r in rows)
        pages = f" (p. {', '.join(map(str, tables))})" if tables else ""
        summary.append(f"| {doc_id} | {n_pages} | {len(c1)} | {len(tables)}{pages} | {c2} |")
    summary_md = "\n".join(summary)  # hors f-string : compatible Python 3.11

    out = ("# Pages dont une partie du contenu est une image (non lue par le pipeline)\n\n"
           "Généré par `python scripts/find_image_pages.py`. Une image est retenue si elle couvre au moins "
           f"{MIN_IMAGE_SHARE:.0%} de la page, n'est pas répétée sur {REPEATED_MIN_PAGES} pages ou plus (logo, fond) "
           f"et ne contient presque pas de texte extractible (< {MAX_TEXT_IN_IMAGE} caractères dans son cadre). "
           "Sans OCR, on ne distingue pas un tableau d'un graphique ou d'une photo : la dernière colonne indique "
           "les pages vérifiées à la main.\n\n"
           f"## Résumé\n\n{summary_md}\n\n"
           f"## 1. Pages en image (image(s) >= {FULL_PAGE_SHARE:.0%} de la page, < {FULL_PAGE_MAX_CHARS} caractères de texte)\n\n"
           f"{table(1)}\n\n## 2. Pages de texte contenant une image non extractible\n\n{table(2)}\n")
    OUT_PATH.parent.mkdir(exist_ok=True)
    OUT_PATH.write_text(out, encoding="utf-8")
    print(summary_md)
    print(f"\n{len(rows)} pages -> {OUT_PATH.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
