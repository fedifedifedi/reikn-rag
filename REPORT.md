# Rapport — Assistant RAG fiable (test technique Reikn)

**Système.** Recherche hybride (BM25 + embeddings multilingues e5, fusion RRF, 2 premiers résultats BM25 garantis,
top-8) → Gemini 3.8 Flash en JSON strict (réponse, `found`, citations doc/page/extrait) → **vérificateur de
citations** déterministe : l'extrait doit exister sur la page citée et chaque nombre ou code de la réponse doit
figurer dans un extrait ; sinon une nouvelle tentative, puis « je ne trouve pas ».

## Résultats (20 questions, gold vérifié à la main)

| | Baseline | Avec vérificateur |
|---|---|---|
| Bonnes réponses | [À COMPLÉTER] / 20 | [À COMPLÉTER] / 20 |
| Bonnes sources | [À COMPLÉTER] / 18 | [À COMPLÉTER] / 18 |
| Inventions | [À COMPLÉTER] | [À COMPLÉTER] |
| « Je ne trouve pas » corrects (Q5, Q17) | [À COMPLÉTER] / 2 | [À COMPLÉTER] / 2 |
| Omissions (« je ne trouve pas » à tort) | [À COMPLÉTER] | [À COMPLÉTER] |

Recherche seule : la bonne page figure dans les 8 extraits envoyés au LLM pour 18 questions sur 18
(`outputs/retrieval_recall.md`). Détail et motif de chaque erreur : `outputs/flash/eval_comparison.md`.

## Coût par question

| Gemini 3.8 Flash | Baseline | Avec vérificateur |
|---|---|---|
| Appels LLM | 1 | [À COMPLÉTER] |
| Tokens entrée / sortie (réflexion comprise) | [À COMPLÉTER] / [À COMPLÉTER] | [À COMPLÉTER] / [À COMPLÉTER] |
| Coût, tarif de lancement (0,75 $ / 3,75 $ par M tokens) | [À COMPLÉTER] $ | [À COMPLÉTER] $ |
| Coût, tarif standard dès le 01/01/2027 (1,50 $ / 7,50 $) | [À COMPLÉTER] $ | [À COMPLÉTER] $ |
| Latence LLM | [À COMPLÉTER] s | [À COMPLÉTER] s |

Coût réel du projet : 0 € (offre gratuite). Recherche et embeddings tournent en local, sans coût d'API. Le
vérificateur n'appelle pas de LLM : il ne coûte que les nouvelles tentatives.

## Limites

- **Tableaux en image, sans OCR.** 65 pages contiennent une image dont le texte n'est pas extractible
  (`outputs/image_pages.md`), dont le bilan et le compte de résultat de BIOSYNEX (A p5-6, p35-36), son CA par zone
  (A p58) et le compte de résultat de Spineway (C p3). Ces chiffres ne sont trouvés que s'ils sont répétés dans du
  texte (ex. Q16 : seule la ligne du tableau de flux, C p5, est citable).
- **Réglage de la recherche observé sur le jeu de test.** La garantie des 2 premiers résultats BM25 a été ajoutée
  après avoir vu Q4 noyée par la fusion RRF (rang 1 en BM25, rang 24 après fusion). C'est un léger sur-apprentissage.
  Le prompt, lui, ne contient que des règles générales.
- **Évaluation.** 20 questions, donc 1 question = 5 points : les écarts sont indicatifs, pas significatifs. Gold
  écrit et vérifié par une seule personne (`eval/gold_checklist.md`). La justesse est jugée par « faits clés »
  (chiffres, termes). La détection d'invention réutilise les règles du vérificateur : une affirmation sans chiffre
  inventée n'est vue qu'en relecture.
- **Vérificateur.** Il contrôle les extraits, les nombres et les codes, pas le sens des phrases. Il peut aussi
  rejeter une bonne réponse (ex. un chiffre recalculé), qui devient alors une omission.
- **Quota gratuit.** Erreurs 503 (« high demand ») et 429 (quota épuisé) pendant les essais. Une série de contrôle
  a été faite avec Gemini 3.1 Flash-Lite (`outputs/lite/`). Le cache disque rend les relances gratuites et
  reproductibles.
- **Corpus de 4 documents.** Index en mémoire, en-tête de document ajouté aux chunks. À l'échelle de milliers de
  documents, il faudrait une base vectorielle et un filtrage par métadonnées (émetteur, exercice).

## Avec un mois de plus

1. **OCR et extraction de tableaux** sur les pages en image, avec un tableau indexé ligne par ligne, en-têtes de
   colonnes compris.
2. **Jeu d'évaluation plus large** : une centaine de questions, une partie tenue à l'écart pour ne régler aucun
   paramètre dessus, deux annotateurs, et un juge LLM calibré sur la relecture manuelle.
3. **Reranker** multilingue (cross-encoder) après la recherche hybride, mesuré par le même rappel@k.
4. **Vérification phrase par phrase** : un modèle d'inférence (NLI) contrôle que chaque affirmation découle des
   extraits cités, au-delà des nombres.
5. **Questions à plusieurs parties** : découpage en sous-questions, une recherche par partie.
6. **Production** : suivi du coût et de la latence par requête, tarif batch (−50 %) pour les traitements en lot.
