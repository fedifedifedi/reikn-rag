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

Développé avec l'aide de Claude Code ; CLAUDE.md contient les instructions données à l'agent.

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

cp .env.example .env        # Windows : copy .env.example .env
                            # puis renseigner LLM_API_KEY (https://aistudio.google.com/apikey)
```

**Windows :** cloner le dépôt dans un chemin court (ex. `C:\dev\reikn-rag`), ou activer la prise en charge
des chemins longs. Sinon `pip install` échoue sur un fichier de `torch` (dépendance de sentence-transformers)
dont le chemin dépasse 260 caractères (« Could not install packages due to an OSError … Long Path »).
Les avertissements Hugging Face au premier lancement (« unauthenticated requests », « symlinks ») sont sans
conséquence : le modèle est téléchargé et mis en cache normalement.

Tout autre fournisseur compatible OpenAI fonctionne en changeant `LLM_BASE_URL`, `LLM_MODEL` et les prix dans `.env`.

## Commandes

```bash
python scripts/download_pdfs.py               # 1. corpus -> data/pdfs/
python -m src.ingest                          # 2. texte page par page -> data/pages.jsonl
python -m eval.check_gold                     #    (contrôle : chaque preuve du gold existe sur sa page)

python -m src.pipeline --mode baseline --out outputs/flash              # 3. sans vérificateur
python -m src.pipeline --mode improved --out outputs/flash --publish    # 4. avec vérificateur (+ ANSWERS.md)
python eval/eval.py --dir outputs/flash                                 # 5. évaluation avant / après
```

Le modèle est celui de `LLM_MODEL` (`.env`) ; `--model` le remplace pour une série, par exemple
`--model gemini-3.1-flash-lite --out outputs/lite` (série de contrôle avec un modèle plus petit). Le nom du
modèle fait partie de la clé du cache : les réponses de deux modèles ne sont jamais mélangées.

Au premier lancement, le modèle d'embeddings est téléchargé depuis Hugging Face et l'index est calculé
(environ 1 min sur CPU), puis mis en cache dans `data/index/`. Les réponses du LLM sont mises en cache dans
`.cache/llm/` : relancer une commande ne consomme pas de quota et redonne les mêmes résultats. Supprimer ce
dossier force de nouveaux appels. Si l'API est saturée (erreur 503 « high demand ») et qu'une série
s'interrompt, il suffit de la relancer : les questions déjà traitées sont relues depuis le cache.

### Démo

```bash
python app.py        # puis ouvrir http://127.0.0.1:7860
```

Trois onglets :
- **Assistant** : on choisit une des 20 questions (ou on tape la sienne) ; la démo affiche la réponse, les
  citations (document, page, extrait, lien « ouvrir le PDF à cette page »), le verdict du vérificateur
  (« Citation vérifiée » ou « Rejetée → je ne trouve pas », avec la raison), puis modèle, tokens, temps et coût
  estimé. Les questions déjà traitées sont servies depuis le cache ; dans « Options », la case « Cache
  seulement » garantit qu'aucun appel à l'API n'est fait (utile si le quota est épuisé).
- **Évaluation** : tableau avant / après lu depuis `outputs/` (ou `outputs/<dossier>/`), chiffres clés en grand.
- **Corpus** : les 4 PDF, leur nombre de pages et les pages en image (non lues, faute d'OCR).

Liens directs pour la présentation : `?q=11&run=1` (pose la question 11), `&cache=1` (sans appel à l'API),
`&model=gemini-3.1-flash-lite`, `?tab=eval`, `?tab=corpus`. Autre port : `python app.py --port 7861`.

### Autres outils

```bash
python scripts/find_image_pages.py   # pages dont le contenu est une image (tableaux sans OCR) -> outputs/image_pages.md
python -m eval.retrieval_recall      # rappel@k des variantes de recherche -> outputs/retrieval_recall.md
```

`eval/gold_checklist.md` liste, pour chaque question, la réponse attendue, les pages et les extraits, avec une
colonne « Vérifié » à cocher à la main.

Test rapide d'une question : `python -m src.retrieve "Quel est le code ISIN de BIOSYNEX ?"` (recherche seule),
`python -m src.pipeline --mode improved --questions 6 --out outputs/test`.

## Livrables

| Fichier | Contenu |
|---|---|
| `ANSWERS.md` | Les 20 réponses finales (Gemini 3.8 Flash, mode improved) avec leurs sources |
| `outputs/flash/answers_baseline.json`, `outputs/flash/answers_improved.json` | Réponses brutes, extraits retrouvés, tentatives rejetées, tokens, latence |
| `outputs/flash/eval_before.md`, `eval_after.md`, `eval_comparison.md` | Évaluation avant / après vérificateur (+ CSV), questions ratées et motif |
| `outputs/lite/` | Même chose avec Gemini 3.1 Flash-Lite (série de contrôle) |
| `outputs/retrieval_recall.md` | Rappel@k des variantes de recherche (BM25, embeddings, hybride…) |
| `outputs/image_pages.md` | Pages dont une partie du contenu est une image, invisible sans OCR |
| `eval/gold_checklist.md` | Checklist de vérification manuelle du gold |
| `app.py`, `ui/style.css`, `ui/effects.js` | Démo Gradio (style et effets visuels, sans dépendance externe) |
| `REPORT.md` | Limites, pistes avec un mois de plus, coût par question |

## Arborescence

```
src/      ingest.py  retrieve.py  textnorm.py  llm.py  generate.py  verify.py  pipeline.py
eval/     gold.json  gold_checklist.md  eval.py  check_gold.py  retrieval_recall.py
scripts/  download_pdfs.py  find_image_pages.py
ui/       style.css  effects.js   (démo : style et animations)
outputs/  réponses, évaluations
app.py  questions.json  .env.example  requirements.txt  README.md  REPORT.md  ANSWERS.md
```
