# Assistant RAG fiable — test technique Reikn

Assistant qui répond à 20 questions sur 4 PDF publics **en s'appuyant uniquement sur ces documents**.
Chaque réponse donne : la réponse, le document, la page du PDF (1-indexée) et un extrait cité mot pour mot.
Si l'information est absente, l'assistant répond exactement « je ne trouve pas ».

| Id | Document | Pages |
|---|---|---|
| A | BIOSYNEX, rapport financier annuel 2024 | 98 |
| B | FREELANCE.COM, rapport annuel 2024 | 182 |
| C | Spineway, comptes consolidés au 31/12/2024 | 29 |
| D | European IP Helpdesk, Mutual NDA (modèle, en anglais) | 9 |

Les PDF ne sont pas versionnés : `scripts/download_pdfs.py` les télécharge depuis les liens officiels
(listés dans le script) et vérifie leur nombre de pages.

## Architecture

```
question ──► recherche hybride ──► 8 extraits ──► LLM (JSON strict) ──► [vérificateur] ──► réponse + citations
             BM25 + embeddings                     answer / found /        mode improved :
             fusion RRF                            citations[doc,page,     1 nouvelle tentative,
             + top-2 BM25 garanti                  quote]                  sinon « je ne trouve pas »
```

| Étape | Fichier | Choix |
|---|---|---|
| Ingestion | `src/ingest.py` | PyMuPDF, une ligne par page (`doc`, `page` 1-indexée, texte brut) dans `data/pages.jsonl` |
| Découpage + recherche | `src/retrieve.py` | Chunks d'environ 1 200 caractères avec chevauchement, page d'origine conservée. BM25 (codes ISIN, RCS, montants exacts) + embeddings multilingues locaux `intfloat/multilingual-e5-small` (question FR → NDA en anglais), fusion RRF, les 2 premiers BM25 toujours gardés, top-8 |
| Génération | `src/generate.py`, `src/llm.py` | Gemini 3.8 Flash via l'endpoint compatible OpenAI, `temperature=0`, sortie JSON. Cache disque, délai entre appels et nouvelles tentatives pour l'offre gratuite |
| Vérification | `src/verify.py` | Règles déterministes, sans LLM : l'extrait cité existe sur la page citée (rapidfuzz ≥ 90, nombres de l'extrait identiques à la page) ; chaque nombre et chaque code de la réponse figure dans un extrait cité |
| Évaluation | `eval/eval.py`, `eval/gold.json` | Gold rempli à la main : bonnes réponses, bonnes sources, inventions, « je ne trouve pas » corrects, coût |

Les mesures qui justifient les choix de recherche sont dans `outputs/retrieval_recall.md` (`python -m eval.retrieval_recall`).

## Installation

Prérequis : Python 3.11 ou plus récent, environ 500 Mo d'espace disque (modèle d'embeddings), une clé API Gemini gratuite.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate    |    Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # puis renseigner LLM_API_KEY (https://aistudio.google.com/apikey)
```

Tout autre fournisseur compatible OpenAI fonctionne en changeant `LLM_BASE_URL`, `LLM_MODEL` et les prix dans `.env`.

## Commandes

```bash
python scripts/download_pdfs.py               # 1. corpus -> data/pdfs/
python -m src.ingest                          # 2. texte page par page -> data/pages.jsonl
python -m eval.check_gold                     #    (contrôle : chaque preuve du gold existe sur sa page)

python -m src.pipeline --mode baseline        # 3. sans vérificateur -> outputs/answers_baseline.json
python -m src.pipeline --mode improved        # 4. avec vérificateur -> outputs/answers_improved.json + ANSWERS.md
python eval/eval.py                           # 5. -> outputs/eval_before.md, eval_after.md, eval_comparison.md (+ CSV)
```

Au premier lancement, le modèle d'embeddings est téléchargé depuis Hugging Face et l'index est calculé
(environ 1 min sur CPU), puis mis en cache dans `data/index/`. Les réponses du LLM sont mises en cache dans
`.cache/llm/` : relancer une commande ne consomme pas de quota et redonne les mêmes résultats. Supprimer ce
dossier force de nouveaux appels.

Test rapide d'une question : `python -m src.retrieve "Quel est le code ISIN de BIOSYNEX ?"` (recherche seule),
`python -m src.pipeline --mode improved --questions 6`.

## Livrables

| Fichier | Contenu |
|---|---|
| `ANSWERS.md` | Les 20 réponses finales (mode improved) avec leurs sources |
| `outputs/answers_baseline.json`, `outputs/answers_improved.json` | Réponses brutes, extraits retrouvés, tentatives rejetées, tokens, latence |
| `outputs/eval_before.md`, `outputs/eval_after.md`, `outputs/eval_comparison.md` | Évaluation avant / après vérificateur (+ CSV) |
| `outputs/retrieval_recall.md` | Rappel@k des variantes de recherche (BM25, embeddings, hybride…) |
| `REPORT.md` | Limites, pistes avec un mois de plus, coût par question |

## Arborescence

```
src/      ingest.py  retrieve.py  textnorm.py  llm.py  generate.py  verify.py  pipeline.py
eval/     gold.json  eval.py  check_gold.py  retrieval_recall.py
scripts/  download_pdfs.py
outputs/  réponses, évaluations
questions.json  .env.example  requirements.txt  README.md  REPORT.md  ANSWERS.md
```
