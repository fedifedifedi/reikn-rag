# Rapport — Assistant RAG fiable (test technique Reikn)

**Système.** Recherche hybride (BM25 + embeddings multilingues e5, fusion RRF, 2 premiers résultats BM25 garantis,
top-8) → `openai/gpt-oss-120b` via Groq, en JSON strict (réponse, `found`, citations doc/page/extrait) →
**vérificateur de citations** déterministe : l'extrait doit exister sur la page citée, et chaque nombre ou code de la
réponse doit figurer dans un extrait cité. Sinon, une nouvelle tentative, puis « je ne trouve pas ».
**Pourquoi gpt-oss-120b :** il est gratuit via Groq et rapide (2 s par réponse). Ses poids sont ouverts, donc on peut
le déployer sur site sans envoyer les documents à un tiers, ce qui compte pour une data room confidentielle.

## Résultats (20 questions, gold vérifié à la main)

| | Baseline, auto | Baseline, relu | Vérificateur, auto | **Vérificateur, relu** |
|---|---|---|---|---|
| Bonnes réponses | 18 / 20 | 18 / 20 | 18 / 20 | **18 / 20** |
| Bonnes sources | 16 / 18 | 15 / 18 | 17 / 18 | **16 / 18** |
| Inventions | 1 | 2 | 0 | **1** |
| « Je ne trouve pas » corrects (Q5, Q17) | 2 / 2 | 2 / 2 | 2 / 2 | **2 / 2** |
| Omissions (« je ne trouve pas » à tort) | 1 | 1 | 1 | **1** |

Le vérificateur supprime une invention sur deux et corrige une source, pour environ 5 % d'appels en plus. Il ne fait
pas trouver plus de réponses : Q1 reste une omission.

« auto » : règles seules ; « relu » : 2 corrections par mode, motivées dans `eval/manual_review.json` (gold
inchangé ; détail dans `outputs/groq/eval_comparison.md`). La bonne page est dans les 8 extraits pour 18 questions
sur 18 (`outputs/retrieval_recall.md`).

**Q11 récupérée** : en baseline, l'extrait cité n'est pas mot pour mot sur la page 16 (score 78/100), donc
1 013 459 € n'est pas étayé. La réponse est rejetée, et la nouvelle tentative cite l'extrait exact (p134).
Les erreurs restantes passent les règles :

- **Q1, omission (modèle trop prudent)** : A p7 (101,2 M€) était le 4ᵉ des 8 extraits.
- **Q14, périmètre non explicite** : « 5,3 M€ en Europe », sans dire que la France est comprise (règle du gold
  écrite avant la série).
- **Q19, affirmation sans chiffre non vérifiée** : « durée indéterminée » vient de la clause 4.1.1, qui n'est pas
  citée : c'est un fait non étayé, donc une invention. **Le vérificateur contrôle les chiffres et les citations, pas
  les affirmations sans chiffre.**

## Coût par question (gpt-oss-120b, mesuré sur les 20 questions)

| | Baseline | Avec vérificateur |
|---|---|---|
| Appels LLM | 1,00 | 1,05 |
| Tokens entrée / sortie (réflexion comprise) | 2 701 / 566 | 2 825 / 586 |
| Latence LLM (Groq) | 1,9 s | 2,0 s |
| Coût, grille payante Groq (0,15 $ / 0,60 $ par M tokens) | 0,00075 $ | 0,00078 $ |

Série complète : 0,016 $ au tarif payant, 0 € en réalité (offre gratuite). La recherche tourne en local, et le
vérificateur n'appelle pas de LLM : il ne coûte que les nouvelles tentatives.

## Limites

- **Images sans OCR** (`outputs/image_pages.md`) : 65 pages contiennent une image non extractible, dont **17 pages
  de tableaux financiers entièrement en image** : A p5-6, p35-36 (états consolidés), p62-64 (comptes sociaux), p75,
  p80 (annexes) ; B p63 (comptes sociaux) ; C p2-4 (bilan, compte de résultat, capitaux propres), p21, 23, 25, 27
  (annexes). Les autres n'ont qu'une partie en image (ex. CA par zone, A p58) ou sont des couvertures. Ces chiffres ne
  sont trouvés que s'ils sont répétés dans le texte.
- **Réglage de la recherche observé sur le jeu de test** : la garantie des 2 premiers BM25 a été ajoutée après avoir
  vu Q4 noyée par la fusion RRF (rang 1 en BM25, 24 après fusion), un léger sur-apprentissage. Le prompt ne contient
  que des règles générales.
- **Gold vérifié à la main, par une seule personne.** `eval/check_gold.py` contrôle que chaque extrait existe sur sa
  page et que chaque chiffre attendu figure dans un extrait. Le sens (périmètre, affirmations sans chiffre) n'est vu
  qu'en relecture.
- **20 questions seulement** : une question vaut 5 points, les écarts sont indicatifs, pas significatifs.
- **Quota gratuit.** Groq : 8 000 tokens par minute, d'où 40 s entre deux appels ; la série a consommé environ
  68 000 tokens. Celui de Gemini, l'alternative, saturait (429, 503). Le cache disque rend les relances gratuites et
  reproductibles.

## Avec un mois de plus

1. **Vérifier chaque affirmation, pas seulement les chiffres** : un modèle d'inférence (NLI) ou un juge LLM calibré
   sur la relecture (Q19).
2. **OCR et extraction de tableaux**, indexés ligne par ligne avec les en-têtes de colonnes.
3. **Jeu de test plus large et séparé** : une centaine de questions, dont une partie tenue à l'écart de tout réglage,
   et deux annotateurs.
4. **Détection des contradictions** : France 774 / international 276 M€ en B p33, 777 / 263 M€ en B p153.
   L'assistant devrait signaler l'écart plutôt que choisir.
