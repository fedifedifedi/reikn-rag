# CLAUDE.md — instructions pour l'agent de code

Ce fichier guide un agent (Claude Code) qui travaille sur ce dépôt. La documentation pour les humains est dans
`README.md` ; le rapport (limites, coût) dans `REPORT.md`.

## Objectif

Assistant qui répond à des questions sur 4 PDF publics **en s'appuyant uniquement sur ces documents**.
Chaque réponse = réponse + document + page du PDF (1-indexée) + extrait cité mot pour mot.
Si l'information est absente : répondre exactement « je ne trouve pas ». **Ne jamais inventer.**
Les 20 questions de test sont dans `questions.json`.

## Corpus (`data/pdfs/`, non versionné)

| Id | Fichier | Contenu | Pages |
|---|---|---|---|
| A | A_biosynex_rfa_2024.pdf | BIOSYNEX, rapport financier annuel 2024 | 98 |
| B | B_freelance_ra_2024.pdf | FREELANCE.COM, rapport annuel 2024 | 182 |
| C | C_spineway_comptes_conso_2024.pdf | Spineway, comptes consolidés 31/12/2024 | 29 |
| D | D_euipr_mutual_nda.pdf | European IP Helpdesk, Mutual NDA (modèle 2021, en anglais) | 9 |

Les liens officiels sont dans `scripts/download_pdfs.py`, qui télécharge et vérifie le nombre de pages.
Texte extractible, pas d'OCR : les pages en image (tableaux financiers notamment) sont invisibles pour le
pipeline (`outputs/image_pages.md`). Le document D est en anglais, les questions en français.

## Architecture

| Étape | Fichier | Rôle |
|---|---|---|
| Ingestion | `src/ingest.py` | PyMuPDF, une ligne par page (`doc`, `page`, texte) dans `data/pages.jsonl` |
| Recherche | `src/retrieve.py` | Chunks (~1 200 caractères, chevauchement, page d'origine conservée) ; BM25 + embeddings multilingues locaux (`intfloat/multilingual-e5-small`) ; fusion RRF ; 2 premiers résultats BM25 toujours gardés ; top-8 |
| Génération | `src/generate.py`, `src/llm.py` | LLM via une API compatible OpenAI (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` dans `.env` ; Groq `openai/gpt-oss-120b` par défaut, Gemini en alternative), `temperature=0`, sortie JSON stricte `{"answer", "found", "citations": [{"doc", "page", "quote"}]}` ; cache disque, délai entre appels, nouvelles tentatives |
| Vérification | `src/verify.py` | Règles déterministes, sans LLM : l'extrait existe sur la page citée (rapidfuzz ≥ 90, nombres identiques à la page) ; chaque nombre et code de la réponse figure dans un extrait cité |
| Pipeline | `src/pipeline.py` | `--mode baseline` (réponse acceptée telle quelle) ou `improved` (vérificateur, 1 nouvelle tentative, sinon « je ne trouve pas ») ; `on_step` facultatif pour suivre les étapes |
| Évaluation | `eval/eval.py`, `eval/gold.json`, `eval/manual_review.json` | Bonnes réponses, bonnes sources, inventions, « je ne trouve pas » corrects, omissions, coût ; scores automatiques et après relecture séparés ; tableaux Markdown + CSV avant / après |
| Démo | `app.py`, `ui/style.css`, `ui/effects.js` | Gradio : onglets Assistant, Évaluation, Corpus |

Invention = réponse affirmative alors que l'information est absente, OU fait non étayé par l'extrait cité.

## Commandes

```bash
python scripts/download_pdfs.py && python -m src.ingest && python -m eval.check_gold
python -m src.pipeline --mode baseline --out outputs/groq
python -m src.pipeline --mode improved --out outputs/groq --publish   # + ANSWERS.md
python eval/eval.py --dir outputs/groq     # outputs/groq = résultats de référence du rendu
python -m eval.retrieval_recall      # rappel@k des variantes de recherche
python app.py                        # démo, http://127.0.0.1:7860
```

## Règles

- Python 3.11+ ; code simple, commenté en français ; chaque choix doit pouvoir s'expliquer en une phrase.
- Ne jamais committer `.env` ni une clé d'API ; `.env.example` reste sans secret.
- Pages toujours 1-indexées, comme dans le lecteur PDF.
- Le prompt ne contient que des règles générales : aucune réponse ni indice propre à une question de test.
- `eval/gold.json` est rédigé et vérifié à la main : ne jamais le modifier pour faire passer l'évaluation.
  Une correction de jugement passe par `eval/manual_review.json`, avec un commentaire.
- Baseline et improved partagent la même recherche et le même premier prompt : seul le vérificateur change,
  pour que l'écart avant / après mesure son effet et rien d'autre.
- Ne pas vider `.cache/llm/` sans raison : il évite de consommer le quota et rend les résultats reproductibles.
  Les 21 fichiers de la série officielle y sont versionnés (`git add -f`) : la démo tourne sans clé depuis un clone.
- Démo : tout le visuel est fait maison (CSS / SVG), sans image, logo ni texte repris d'un site tiers ;
  lisibilité d'abord, animations discrètes, respect de `prefers-reduced-motion`.
- Mesurer avant d'affirmer : tout chiffre cité dans un document vient d'un fichier de `outputs/`.
