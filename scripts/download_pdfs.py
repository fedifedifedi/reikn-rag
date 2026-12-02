"""Télécharge les 4 PDF du corpus depuis leurs liens officiels vers data/pdfs/.

Usage : python scripts/download_pdfs.py [--force]

Pour chaque document :
  1. téléchargement (sauf si le fichier existe déjà et que --force n'est pas passé) ;
  2. vérification que c'est bien un PDF (signature "%PDF") ;
  3. vérification du nombre de pages attendu (cf. énoncé), avec PyMuPDF.
Le script s'arrête avec un code d'erreur si un contrôle échoue, pour ne pas
construire l'index sur un corpus incomplet ou sur une mauvaise version.
"""

import argparse
import sys
from pathlib import Path

import pymupdf
import requests

ROOT = Path(__file__).resolve().parent.parent
PDF_DIR = ROOT / "data" / "pdfs"

# Id du document -> (nom de fichier local, URL officielle, nombre de pages attendu)
CORPUS = {
    "A": (
        "A_biosynex_rfa_2024.pdf",
        "https://www.biosynex.com/wp-content/uploads/2025/05/Rapport-Financier-annuel-2024.pdf",
        98,
    ),
    "B": (
        "B_freelance_ra_2024.pdf",
        "https://investors.freelance.com/wp-content/uploads/2025/05/RAPPORTANNUEL2024-avec-compression.pdf",
        182,
    ),
    "C": (
        "C_spineway_comptes_conso_2024.pdf",
        "https://spineway.com/fr/download-document/250",
        29,
    ),
    "D": (
        "D_euipr_mutual_nda.pdf",
        "https://intellectual-property-helpdesk.ec.europa.eu/document/download/"
        "349d70f8-ab95-4072-a4f2-30feb741cc74_en?filename=Mutual+Non-Disclosure+Agreement.pdf",
        9,
    ),
}

# Certains sites refusent les requêtes sans User-Agent de navigateur.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; pdf-downloader/1.0)"}


def download(url: str, dest: Path, attempts: int = 3) -> None:
    """Télécharge en streaming, avec quelques tentatives (les gros PDF subissent parfois
    des coupures réseau / SSL passagères)."""
    last_error = None
    for attempt in range(1, attempts + 1):
        try:
            with requests.get(url, headers=HEADERS, timeout=120, allow_redirects=True, stream=True) as resp:
                resp.raise_for_status()
                content = b"".join(resp.iter_content(chunk_size=1 << 16))
            if not content.startswith(b"%PDF"):
                raise ValueError(f"le contenu reçu n'est pas un PDF (Content-Type: {resp.headers.get('Content-Type')})")
            dest.write_bytes(content)
            return
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            print(f"    tentative {attempt}/{attempts} échouée : {exc}")
    raise RuntimeError(f"échec après {attempts} tentatives : {last_error}")


def count_pages(path: Path) -> int:
    with pymupdf.open(path) as doc:
        return doc.page_count


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="re-télécharger même si le fichier existe")
    args = parser.parse_args()

    PDF_DIR.mkdir(parents=True, exist_ok=True)
    errors = 0
    for doc_id, (filename, url, expected_pages) in CORPUS.items():
        dest = PDF_DIR / filename
        try:
            if dest.exists() and not args.force:
                print(f"[{doc_id}] déjà présent : {filename}")
            else:
                print(f"[{doc_id}] téléchargement de {url}")
                download(url, dest)
            pages = count_pages(dest)
            status = "OK" if pages == expected_pages else "ERREUR"
            print(f"[{doc_id}] {filename} : {pages} pages (attendu {expected_pages}) -> {status}")
            if pages != expected_pages:
                errors += 1
        except Exception as exc:  # on continue avec les autres documents, puis on échoue globalement
            print(f"[{doc_id}] ÉCHEC : {exc}")
            errors += 1

    if errors:
        print(f"\n{errors} document(s) en erreur. Relancer le script ; pour C, lien de secours : "
              "https://spineway.com/fr/regulated-info")
        return 1
    print("\nCorpus complet et vérifié.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
