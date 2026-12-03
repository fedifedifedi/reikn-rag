# Pages dont une partie du contenu est une image (non lue par le pipeline)

Généré par `python scripts/find_image_pages.py`. Une image est retenue si elle couvre au moins 3% de la page, n'est pas répétée sur 5 pages ou plus (logo, fond) et ne contient presque pas de texte extractible (< 20 caractères dans son cadre). Sans OCR, on ne distingue pas un tableau d'un graphique ou d'une photo : la dernière colonne indique les pages vérifiées à la main.

## Résumé

| Doc | Pages | Pages en image | dont tableaux financiers (vérifié à la main) | Pages de texte avec image non extractible |
|---|---|---|---|---|
| A | 98 | 10 | 9 (p. 5, 6, 35, 36, 62, 63, 64, 75, 80) | 34 |
| B | 182 | 3 | 1 (p. 63) | 5 |
| C | 29 | 7 | 7 (p. 2, 3, 4, 21, 23, 25, 27) | 6 |
| D | 9 | 0 | 0 | 0 |

## 1. Pages en image (image(s) >= 30% de la page, < 800 caractères de texte)

| Doc | Page | Images | Part de la page | Caractères de texte | Contenu (vérifié à la main) |
|---|---|---|---|---|---|
| A | 1 | 1 | 61% | 0 | couverture |
| A | 5 | 1 | 50% | 124 | bilan consolidé |
| A | 6 | 2 | 46% | 167 | compte de résultat et flux consolidés |
| A | 35 | 1 | 50% | 185 | bilan consolidé |
| A | 36 | 2 | 46% | 128 | compte de résultat et flux consolidés |
| A | 62 | 2 | 58% | 137 | bilan social (actif) |
| A | 63 | 2 | 62% | 70 | bilan social (passif) |
| A | 64 | 2 | 67% | 75 | compte de résultat social |
| A | 75 | 2 | 48% | 361 | annexe sociale : honoraires, immobilisations |
| A | 80 | 2 | 31% | 453 | annexe sociale : R&D, fonds commercial, produits à recevoir |
| B | 1 | 1 | 100% | 19 | couverture |
| B | 60 | 1 | 45% | 262 | liste des filiales (sans montants) |
| B | 63 | 3 | 34% | 104 | comptes sociaux résumés de FREELANCE.COM SA |
| C | 2 | 2 | 40% | 27 | bilan consolidé |
| C | 3 | 1 | 43% | 33 | compte de résultat consolidé |
| C | 4 | 1 | 40% | 57 | variation des capitaux propres consolidés |
| C | 21 | 2 | 52% | 205 | annexe : immobilisations |
| C | 23 | 3 | 36% | 640 | annexe : autres créances, trésorerie, provisions |
| C | 25 | 1 | 31% | 383 | annexe : passifs circulants |
| C | 27 | 2 | 48% | 479 | annexe : résultat financier et exceptionnel |

## 2. Pages de texte contenant une image non extractible

| Doc | Page | Images | Part de la page | Caractères de texte | Contenu (vérifié à la main) |
|---|---|---|---|---|---|
| A | 10 | 2 | 14% | 3190 |  |
| A | 15 | 2 | 37% | 1112 |  |
| A | 19 | 1 | 9% | 3494 |  |
| A | 23 | 1 | 4% | 2674 |  |
| A | 24 | 1 | 25% | 2521 |  |
| A | 26 | 1 | 11% | 1841 |  |
| A | 27 | 1 | 9% | 2136 |  |
| A | 28 | 1 | 7% | 2298 |  |
| A | 39 | 2 | 15% | 2889 |  |
| A | 42 | 1 | 17% | 2493 |  |
| A | 46 | 3 | 20% | 1401 |  |
| A | 49 | 1 | 29% | 1057 |  |
| A | 51 | 1 | 13% | 2295 |  |
| A | 52 | 3 | 24% | 1366 |  |
| A | 53 | 3 | 31% | 1792 |  |
| A | 54 | 1 | 10% | 5885 |  |
| A | 55 | 1 | 6% | 4357 |  |
| A | 56 | 3 | 24% | 472 |  |
| A | 58 | 1 | 5% | 2273 | chiffre d'affaires par zone |
| A | 59 | 2 | 19% | 1374 |  |
| A | 60 | 1 | 11% | 2272 |  |
| A | 61 | 1 | 9% | 2671 |  |
| A | 67 | 1 | 10% | 3083 |  |
| A | 70 | 1 | 9% | 3439 |  |
| A | 72 | 2 | 26% | 2043 |  |
| A | 73 | 1 | 5% | 2957 |  |
| A | 77 | 1 | 24% | 1223 |  |
| A | 78 | 2 | 35% | 1149 |  |
| A | 79 | 1 | 5% | 4140 |  |
| A | 81 | 1 | 9% | 3352 |  |
| A | 85 | 1 | 13% | 1234 |  |
| A | 86 | 1 | 15% | 1084 |  |
| A | 87 | 2 | 29% | 418 |  |
| A | 88 | 2 | 32% | 861 |  |
| B | 66 | 1 | 20% | 183 | chiffres clés consolidés (CA, EBITDA) |
| B | 68 | 1 | 26% | 2 |  |
| B | 85 | 2 | 12% | 1663 |  |
| B | 86 | 2 | 32% | 1412 |  |
| B | 97 | 1 | 20% | 2120 |  |
| C | 20 | 1 | 21% | 2011 |  |
| C | 22 | 2 | 15% | 1600 |  |
| C | 24 | 2 | 19% | 1821 |  |
| C | 26 | 1 | 11% | 817 |  |
| C | 28 | 1 | 13% | 982 |  |
| C | 29 | 2 | 30% | 1019 |  |
