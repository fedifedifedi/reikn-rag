"""Normalisation de texte partagée par l'index (BM25) et le vérificateur de citations.

Le texte brut de data/pages.jsonl n'est JAMAIS modifié (c'est lui qu'on affiche).
Ces fonctions produisent des versions normalisées pour la recherche et la comparaison.
"""

import re
import unicodedata

# "Confi-\ndential" -> "Confidential" : tiret de fin de ligne entre deux lettres.
_HYPHEN_BREAK = re.compile(r"(?<=[^\W\d_])-\n(?=[^\W\d_])")


def dehyphenate(text: str) -> str:
    """Recolle les mots coupés en fin de ligne (fréquent dans le doc D)."""
    return _HYPHEN_BREAK.sub("", text)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")


def normalize_for_match(text: str) -> str:
    """Forme canonique pour comparer une citation à une page :
    mots recollés, apostrophes/tirets unifiés, minuscules, espaces compactés."""
    text = dehyphenate(text)
    text = text.replace("’", "'").replace("‘", "'").replace("–", "-").replace("—", "-")
    text = text.replace(" ", " ").replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip().lower()


# Mots vides FR + EN : sans eux, BM25 donnerait du poids à « quel », « est », « the »...
STOPWORDS = set("""
a au aux avec ce ces cette d dans de des du elle en est et etre il ils l la le les leur lui
ma mais me meme mes moi mon ne nos notre nous on ou par pas pour qu que qui sa se ses son
sont sur ta te tes toi ton tu un une vos votre vous y quel quelle quels quelles combien comment
ou t s n c j m a-t-il a-t-elle ete etait sera
the of and to in for on is are be by with as at or an a that this which it its from
""".split())

_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Tokenisation BM25 : sans accents, minuscules, mots alphanumériques, sans mots vides.
    Racinisation légère : on retire le « s » final des mots de plus de 3 lettres
    (acquisitions -> acquisition). Les codes (FR0011005933, ALBIO) restent intacts."""
    text = strip_accents(dehyphenate(text)).lower()
    tokens = []
    for tok in _TOKEN.findall(text):
        if tok in STOPWORDS:
            continue
        if len(tok) > 3 and tok.endswith("s") and not tok.isdigit():
            tok = tok[:-1]
        tokens.append(tok)
    return tokens
