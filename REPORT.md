# Rapport — Assistant RAG fiable (test technique Reikn)

**Système.** Recherche hybride (BM25 + embeddings multilingues e5, fusion RRF, 2 premiers résultats BM25 garantis,
top-8) → `openai/gpt-oss-120b` via Groq, en JSON strict (réponse, `found`, citations doc/page/extrait) →
**vérificateur de citations** déterministe : l'extrait doit exister sur la page citée, et chaque nombre ou code de la
réponse doit figurer dans un extrait cité. Sinon, une nouvelle tentative, puis « je ne trouve pas ».

## Résultats (20 questions, gold vérifié à la main)

| | Baseline, auto | Baseline, relu | Vérificateur, auto | **Vérificateur, relu** |
|---|---|---|---|---|
| Bonnes réponses | 18 / 20 | 18 / 20 | 18 / 20 | **18 / 20** |
| Bonnes sources | 16 / 18 | 15 / 18 | 17 / 18 | **16 / 18** |
| Inventions | 1 | 2 | 0 | **1** |
| « Je ne trouve pas » corrects (Q5, Q17) | 2 / 2 | 2 / 2 | 2 / 2 | **2 / 2** |
| Omissions (« je ne trouve pas » à tort) | 1 | 1 | 1 | **1** |

« auto » : règles seules. « relu » : après relecture manuelle (2 corrections par mode, chacune motivée dans
`eval/manual_review.json` ; le gold n'a pas bougé). Détail : `outputs/groq/eval_comparison.md`. Recherche seule : la
bonne page est dans les 8 extraits pour 18 questions sur 18 (`outputs/retrieval_recall.md`).

**Ce que le vérificateur apporte : Q11 récupérée.** En baseline, le modèle cite la page 16 avec un extrait qui n'y
figure pas mot pour mot (score 78/100) : le prix de 1 013 459 € n'est donc pas étayé, ce qui compte comme une
invention. Le vérificateur rejette la réponse ; à la nouvelle tentative, le modèle cite l'extrait exact (p134). Il
coûte 1 appel de plus sur 20 questions. Les erreurs restantes passent ses règles :

- **Q1, omission (modèle trop prudent).** Il répond « je ne trouve pas », alors que A p7 (101,2 M€) était le 4ᵉ
  des 8 extraits.
- **Q14, périmètre non explicite.** « 5,3 M€ en Europe » sans dire que la France est comprise. Les chiffres sont
  justes, mais la règle du gold, écrite avant la série, exige le périmètre.
- **Q19, affirmation sans chiffre non vérifiée.** « Durée indéterminée » est juste, mais vient de la clause 4.1.1,
  qui n'est pas citée : c'est un fait non étayé par un extrait, donc une invention. **Le vérificateur contrôle les
  chiffres et les citations, pas les affirmations sans chiffre.**

## Coût par question (gpt-oss-120b, mesuré sur les 20 questions)

| | Baseline | Avec vérificateur |
|---|---|---|
| Appels LLM | 1,00 | 1,05 |
| Tokens entrée / sortie (réflexion comprise) | 2 701 / 566 | 2 825 / 586 |
| Latence LLM (Groq) | 1,9 s | 2,0 s |
| Coût, grille payante Groq (0,15 $ / 0,60 $ par M tokens) | 0,00075 $ | 0,00078 $ |

Série complète avec vérificateur : 0,016 $ au tarif payant. Coût réel : 0 € (offre gratuite). Recherche et
embeddings tournent en local, et le vérificateur n'appelle pas de LLM : il ne coûte que les nouvelles tentatives.

## Limites

- **Tableaux en image, sans OCR.** 65 pages contiennent une image dont le texte n'est pas extractible
  (`outputs/image_pages.md`) : bilan et compte de résultat de BIOSYNEX (A p5-6, p35-36), compte de résultat de
  Spineway (C p3). Ces chiffres ne sont trouvés que s'ils sont répétés dans le texte.
- **Réglage de la recherche observé sur le jeu de test.** La garantie des 2 premiers résultats BM25 a été ajoutée
  après avoir vu Q4 noyée par la fusion RRF (rang 1 en BM25, rang 24 après fusion) : c'est un léger
  sur-apprentissage. Le prompt, lui, ne contient que des règles générales.
- **Gold vérifié à la main, par une seule personne** (`eval/gold_checklist.md`). `eval/check_gold.py` contrôle que
  chaque extrait existe sur sa page et que chaque chiffre attendu figure dans un extrait. La justesse est jugée par
  « faits clés » ; le sens (périmètre, affirmations sans chiffre) n'est vu qu'en relecture.
- **20 questions seulement** : une question vaut 5 points, les écarts sont indicatifs, pas significatifs.
- **Quota gratuit.** Groq limite gpt-oss-120b à 8 000 tokens par minute, d'où 40 s entre deux appels ; la série
  complète a consommé environ 68 000 tokens. Gemini reste possible (`.env.example`), mais son quota gratuit saturait
  (erreurs 429 et 503). Le cache disque rend les relances gratuites et reproductibles.

## Avec un mois de plus

1. **Vérifier chaque affirmation, pas seulement les chiffres** : un modèle d'inférence (NLI) ou un juge LLM calibré
   sur la relecture contrôle que chaque phrase découle des extraits cités (Q19).
2. **OCR et extraction de tableaux** sur les pages en image, indexés ligne par ligne avec les en-têtes de colonnes.
3. **Jeu de test plus large et séparé** : une centaine de questions, dont une partie tenue à l'écart de tout
   réglage, et deux annotateurs.
4. **Détection des contradictions** entre passages : B p33 donne France 774 M€ / international 276 M€, B p153 donne
   777 / 263 M€. L'assistant devrait signaler l'écart plutôt que choisir.
