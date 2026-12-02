# Rappel@k du retrieval (sans LLM)

18 questions avec page de référence (Q5 et Q17, « je ne trouve pas », exclues). R@k = part des questions dont une page acceptée est dans les k premiers chunks. MRR = moyenne de 1/rang du premier bon chunk.

|                                           | R@1   | R@3   | R@5   | R@8   | R@10   | MRR   |
|:------------------------------------------|:------|:------|:------|:------|:-------|:------|
| BM25                                      | 83%   | 94%   | 94%   | 94%   | 94%    | 88%   |
| Embeddings                                | 44%   | 72%   | 72%   | 83%   | 83%    | 60%   |
| Hybride RRF                               | 78%   | 89%   | 94%   | 94%   | 94%    | 85%   |
| Hybride RRF + filtre doc                  | 67%   | 89%   | 89%   | 89%   | 89%    | 77%   |
| Hybride RRF + top-2 BM25 garanti (retenu) | 83%   | 94%   | 100%  | 100%  | 100%   | 89%   |
| BM25 (sans en-tête)                       | 61%   | 78%   | 89%   | 89%   | 94%    | 73%   |
| Embeddings (sans en-tête)                 | 50%   | 50%   | 61%   | 78%   | 83%    | 56%   |
| Hybride RRF (sans en-tête)                | 61%   | 78%   | 83%   | 94%   | 94%    | 71%   |

## Rang du premier bon chunk par question (– = absent du top 50)

|     |   BM25 | Embeddings   |   Hybride RRF |   Hybride RRF + filtre doc |   Hybride RRF + top-2 BM25 garanti (retenu) |   BM25 (sans en-tête) | Embeddings (sans en-tête)   |   Hybride RRF (sans en-tête) |
|:----|-------:|:-------------|--------------:|---------------------------:|--------------------------------------------:|----------------------:|:----------------------------|-----------------------------:|
| Q1  |     13 | 6            |             2 |                          3 |                                           4 |                     9 | 6                           |                            2 |
| Q2  |      1 | 2            |             1 |                          1 |                                           1 |                     1 | 1                           |                            1 |
| Q3  |      1 | 1            |             1 |                          1 |                                           1 |                     1 | 1                           |                            1 |
| Q4  |      1 | –            |            24 |                         29 |                                           1 |                     1 | 43                          |                            8 |
| Q6  |      1 | 24           |             2 |                          3 |                                           1 |                     1 | 39                          |                            1 |
| Q7  |      1 | 1            |             1 |                          1 |                                           1 |                     1 | 1                           |                            1 |
| Q8  |      1 | 2            |             1 |                          2 |                                           1 |                     2 | 1                           |                            2 |
| Q9  |      1 | 2            |             1 |                          1 |                                           1 |                     1 | 4                           |                            1 |
| Q10 |      1 | 1            |             1 |                          1 |                                           1 |                     1 | 1                           |                            3 |
| Q11 |      1 | 3            |             1 |                          2 |                                           1 |                     2 | 4                           |                            1 |
| Q12 |      1 | 6            |             1 |                          1 |                                           1 |                     1 | 7                           |                            1 |
| Q13 |      2 | 1            |             1 |                          1 |                                           2 |                     2 | 1                           |                            1 |
| Q14 |      1 | 1            |             1 |                          1 |                                           1 |                     1 | 1                           |                            1 |
| Q15 |      1 | 1            |             1 |                          1 |                                           1 |                     1 | 1                           |                            1 |
| Q16 |      1 | 36           |             4 |                         11 |                                           1 |                     1 | –                           |                           18 |
| Q18 |      3 | 2            |             1 |                          1 |                                           3 |                     4 | 9                           |                            5 |
| Q19 |      1 | 1            |             1 |                          1 |                                           1 |                     4 | 1                           |                            1 |
| Q20 |      1 | 1            |             1 |                          1 |                                           1 |                    16 | 6                           |                            7 |
