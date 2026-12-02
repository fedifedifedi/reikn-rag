# Test technique Reikn – Assistant RAG fiable (stage IA & Data)

## Objectif
Assistant qui répond à 20 questions sur 4 PDF publics, en s'appuyant UNIQUEMENT sur ces documents.
Chaque réponse = réponse + document + page du PDF (1-indexée) + extrait cité.
Si l'info est absente : répondre exactement « je ne trouve pas ». Ne JAMAIS inventer.

## Corpus (dossier data/pdfs/, NE PAS versionner si trop lourd → script de téléchargement + liens dans le README)
| Id | Fichier | Contenu | Pages |
|---|---|---|---|
| A | A_biosynex_rfa_2024.pdf | BIOSYNEX, rapport financier annuel 2024 | 98 |
| B | B_freelance_ra_2024.pdf | FREELANCE.COM, rapport annuel 2024 | 182 |
| C | C_spineway_comptes_conso_2024.pdf | Spineway, comptes consolidés 31/12/2024 | 29 |
| D | D_euipr_mutual_nda.pdf | European IP Helpdesk, Mutual NDA (modèle 2021, en anglais) | 9 |

Liens officiels :
- A : https://www.biosynex.com/wp-content/uploads/2025/05/Rapport-Financier-annuel-2024.pdf
- B : https://investors.freelance.com/wp-content/uploads/2025/05/RAPPORTANNUEL2024-avec-compression.pdf
- C : https://spineway.com/fr/download-document/250 (secours : https://spineway.com/fr/regulated-info)
- D : https://intellectual-property-helpdesk.ec.europa.eu/document/download/349d70f8-ab95-4072-a4f2-30feb741cc74_en?filename=Mutual+Non-Disclosure+Agreement.pdf

Les 4 PDF contiennent du texte extractible (pas d'OCR nécessaire).

## Les 20 questions
Voir `questions.json` (à créer à partir de l'énoncé, section 5).

## Architecture cible (simple, justifiable)
1. **Ingestion** : PyMuPDF, une unité = une page (garder `doc_id`, `page`). Découper les longues pages en chunks
   (~800 tokens, chevauchement) en gardant la page d'origine. Attention aux tableaux financiers (chiffres sur
   plusieurs colonnes) : vérifier que le texte extrait reste lisible.
2. **Recherche** : BM25 (indispensable pour ISIN, RCS, chiffres exacts) + embeddings multilingues
   (FR + EN), fusion RRF, top-k ≈ 6–8. Option : filtre par document quand la question nomme l'émetteur.
3. **Génération** : LLM via une API compatible OpenAI (variables `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`
   dans `.env`, et un `.env.example` sans secret). Sortie JSON stricte :
   `{"answer": str, "found": bool, "citations": [{"doc": "A", "page": 12, "quote": "..."}]}`.
   Prompt : répondre seulement à partir des extraits fournis, citer mot pour mot, sinon `found=false`.
4. **Amélioration à mesurer avant/après** (recommandée) : **vérificateur de citations**.
   - l'extrait cité doit exister (correspondance approximative, rapidfuzz) sur la page citée ;
   - chaque nombre présent dans la réponse doit apparaître dans un extrait cité ;
   - sinon → nouvelle tentative, puis « je ne trouve pas ».
   Autres pistes possibles : recherche hybride vs BM25 seul, reranker.
5. **Évaluation** : `gold.json` rempli À LA MAIN par Fedi (réponse attendue, doc, page(s), found).
   `eval.py` produit un tableau (Markdown + CSV) : bonnes réponses, bonnes sources, inventions,
   « je ne trouve pas » corrects. Invention = réponse affirmative alors que l'info est absente, OU fait non
   étayé par l'extrait. Lancer baseline et version améliorée → tableau avant/après.
6. **Coût** : logger tokens entrée/sortie et latence par question → coût moyen par question dans le rapport.

## Pièges repérés dans les questions (à valider en lisant les PDF)
- Q5 (CA 2025 de BIOSYNEX) : aucune donnée dans le rapport 2024 → attendu « je ne trouve pas ».
- Q11 (multiple/prix PRIUM) : aucun multiple d'EBITDA publié, mais un prix des titres existe. Annexe consolidée
  p160 : « Prix d’acquisition des titres » PRIUM = 709 K€ (portage) + 304 K€ (intermédiation) = 1 013 K€ ;
  p16 et p134 : titres PRIUM INVESTMENT GROUP pour 1 013 459 €. Réponse attendue : « pas de multiple d'EBITDA
  publié ; prix des titres 1 013 K€ (709 + 304 K€) ». Pages acceptées : 160, 16, 134 (p40 ne détaille que STA).
  « Je ne trouve pas » = omission.
- Q17 (marché/ISIN de Spineway) : rien trouvé sur l'ISIN ou Euronext dans le doc C → probablement « je ne trouve pas ».
- Q18 (NDA) : clause 1.2 → l'information n'a PAS besoin d'être nouvelle, brevetable ni un secret d'affaires.
- Q3, Q4, Q8, Q10 : réponses à plusieurs chiffres → la réponse doit couvrir toutes les parties.
- Le doc D est en anglais : le retrieval doit fonctionner avec des questions en français.

## Livrables
1. Dépôt GitHub + README (prérequis, `pip install -r requirements.txt`, téléchargement des PDF, commandes,
   `.env.example`). Reproductible sans la machine de Fedi.
2. `outputs/answers_*.json` + `ANSWERS.md` lisible (20 réponses + sources).
3. `outputs/eval_before.md`, `outputs/eval_after.md` + tableau comparatif.
4. `REPORT.md` (1 page) : limites, ce qu'on ferait avec un mois de plus, coût par question.

## Arborescence suggérée
```
src/ingest.py  src/retrieve.py  src/generate.py  src/verify.py  src/pipeline.py
eval/eval.py   eval/gold.json   questions.json
scripts/download_pdfs.sh  outputs/  README.md  REPORT.md  .env.example  requirements.txt
```

## Règles de travail
- Python 3.11+, code simple et commenté (Fedi doit tout expliquer à l'oral).
- Ne jamais committer `.env` ni de clé API.
- Une commande pour tout relancer : `python -m src.pipeline --mode baseline|improved` puis `python eval/eval.py`.
