"""Recherche hybride : chunks + BM25 (lexical) + embeddings e5 (sémantique) + fusion RRF.

Pourquoi deux moteurs ?
  - BM25 retrouve les correspondances exactes : codes ISIN, n° RCS, noms propres, montants.
  - Les embeddings retrouvent les reformulations et le cross-langue
    (question en français -> clause du NDA en anglais).
  - La fusion RRF (Reciprocal Rank Fusion) combine les deux classements sans avoir à calibrer
    leurs scores, qui ne sont pas comparables : score(chunk) = somme sur les moteurs de 1 / (60 + rang).

Usage rapide : python -m src.retrieve "Quel est le code ISIN de BIOSYNEX ?"
"""

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from rank_bm25 import BM25Okapi

from src.textnorm import dehyphenate, strip_accents, tokenize

ROOT = Path(__file__).resolve().parent.parent
PAGES_PATH = ROOT / "data" / "pages.jsonl"
INDEX_DIR = ROOT / "data" / "index"

CHUNK_CHARS = 1200    # ~350-450 tokens : reste sous la limite de 512 tokens de multilingual-e5-small
OVERLAP_CHARS = 200   # chevauchement pour ne pas couper une phrase clé entre deux chunks
RRF_K = 60            # constante standard de RRF
N_CANDIDATES = 50     # nombre de candidats pris dans chaque moteur avant fusion
BM25_GUARANTEED = 2   # les 2 premiers résultats BM25 sont toujours gardés (voir rank_hybrid_bm25_first)
TOP_K = 8             # nombre de chunks envoyés au LLM (~3 000 tokens de contexte)

# En-tête ajouté au texte INDEXÉ (pas au texte cité) : beaucoup de pages ne nomment pas l'émetteur,
# alors que les questions le nomment toujours.
DOC_HEADERS = {
    "A": "BIOSYNEX – Rapport financier annuel 2024",
    "B": "FREELANCE.COM – Rapport annuel 2024",
    "C": "Spineway – Comptes consolidés au 31 décembre 2024",
    "D": "European IP Helpdesk – Modèle d'accord de confidentialité mutuel (Mutual Non-Disclosure Agreement, NDA)",
}

# Filtre optionnel : si la question nomme un émetteur, on ne cherche que dans son document.
DOC_KEYWORDS = {
    "A": ["biosynex"],
    "B": ["freelance"],
    "C": ["spineway"],
    "D": ["nda", "ip helpdesk", "non-disclosure", "confidentialite", "partie receptrice", "partie divulgatrice"],
}


def detect_doc(question: str) -> str | None:
    """Renvoie l'id du document nommé dans la question, ou None si aucun / plusieurs."""
    q = strip_accents(question).lower()
    found = [doc for doc, kws in DOC_KEYWORDS.items() if any(re.search(rf"\b{re.escape(k)}\b", q) for k in kws)]
    return found[0] if len(found) == 1 else None


def chunk_page(text: str) -> list[str]:
    """Découpe une page en chunks d'environ CHUNK_CHARS caractères, sur des frontières de ligne,
    avec OVERLAP_CHARS de chevauchement. Une page courte donne un seul chunk."""
    lines = [l for l in text.split("\n")]
    chunks, current = [], []
    for line in lines:
        if current and len("\n".join(current + [line])) > CHUNK_CHARS:
            chunks.append("\n".join(current))
            # chevauchement : on reprend les dernières lignes du chunk précédent
            overlap, size = [], 0
            for prev in reversed(current):
                if size + len(prev) > OVERLAP_CHARS:
                    break
                overlap.insert(0, prev)
                size += len(prev) + 1
            current = overlap
        current.append(line)
    if current:
        chunks.append("\n".join(current))
    return [c for c in chunks if len(c.strip()) >= 30]


def build_chunks(use_header: bool = True) -> list[dict]:
    chunks = []
    for page in map(json.loads, PAGES_PATH.open(encoding="utf-8")):
        text = dehyphenate(page["text"])  # "Confi-\ndential" -> "Confidential"
        for i, piece in enumerate(chunk_page(text)):
            index_text = f"{DOC_HEADERS[page['doc']]}\n{piece}" if use_header else piece
            chunks.append({"id": f"{page['doc']}-p{page['page']}-c{i}", "doc": page["doc"],
                           "page": page["page"], "text": piece, "index_text": index_text})
    return chunks


class Retriever:
    def __init__(self, use_header: bool = True, model_name: str | None = None) -> None:
        load_dotenv(ROOT / ".env")
        self.model_name = model_name or os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-small")
        self.chunks = build_chunks(use_header)
        self.bm25 = BM25Okapi([tokenize(c["index_text"]) for c in self.chunks])
        self._model = None
        self.embeddings = self._load_or_compute_embeddings()

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer  # import lent : seulement si besoin
            self._model = SentenceTransformer(self.model_name)
        return self._model

    def _load_or_compute_embeddings(self) -> np.ndarray:
        """Embeddings des chunks, mis en cache sur disque (clé = modèle + contenu des chunks)."""
        key = hashlib.sha256((self.model_name + "".join(c["index_text"] for c in self.chunks)).encode()).hexdigest()[:16]
        path = INDEX_DIR / f"emb_{key}.npy"
        if path.exists():
            return np.load(path)
        INDEX_DIR.mkdir(parents=True, exist_ok=True)
        # e5 attend le préfixe "passage: " pour les documents et "query: " pour les requêtes.
        emb = self.model.encode([f"passage: {c['index_text']}" for c in self.chunks],
                                batch_size=32, normalize_embeddings=True, show_progress_bar=True)
        np.save(path, emb)
        return emb

    # --- moteurs : renvoient une liste d'indices de chunks, du meilleur au moins bon ---

    def _allowed(self, doc_filter: str | None) -> np.ndarray:
        return np.array([doc_filter is None or c["doc"] == doc_filter for c in self.chunks])

    def rank_bm25(self, query: str, doc_filter: str | None = None, n: int = N_CANDIDATES) -> list[int]:
        scores = self.bm25.get_scores(tokenize(query))
        scores = np.where(self._allowed(doc_filter), scores, -np.inf)
        return [int(i) for i in np.argsort(-scores)[:n] if np.isfinite(scores[i])]

    def rank_embeddings(self, query: str, doc_filter: str | None = None, n: int = N_CANDIDATES) -> list[int]:
        q = self.model.encode([f"query: {query}"], normalize_embeddings=True)[0]
        scores = self.embeddings @ q  # similarité cosinus (vecteurs normalisés)
        scores = np.where(self._allowed(doc_filter), scores, -np.inf)
        return [int(i) for i in np.argsort(-scores)[:n] if np.isfinite(scores[i])]

    def rank_hybrid(self, query: str, doc_filter: str | None = None, n: int = N_CANDIDATES) -> list[int]:
        fused: dict[int, float] = {}
        for ranking in (self.rank_bm25(query, doc_filter, n), self.rank_embeddings(query, doc_filter, n)):
            for rank, idx in enumerate(ranking, start=1):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank)
        return sorted(fused, key=fused.get, reverse=True)

    def rank_hybrid_bm25_first(self, query: str, doc_filter: str | None = None, n: int = N_CANDIDATES,
                               n_bm25: int = BM25_GUARANTEED) -> list[int]:
        """Hybride RRF, mais les n_bm25 premiers résultats BM25 sont placés en tête.
        Raison (mesurée dans outputs/retrieval_recall.md) : sur ce corpus, BM25 est le moteur le plus
        fiable (R@1 = 83 %, contre 78 % pour la fusion RRF seule) ; avec RRF seule, un excellent résultat BM25 que les embeddings classent mal
        peut être noyé (Q4 : rang 1 en BM25, rang 24 après fusion)."""
        top_bm25 = self.rank_bm25(query, doc_filter, n)[:n_bm25]
        return top_bm25 + [i for i in self.rank_hybrid(query, doc_filter, n) if i not in top_bm25]

    def search(self, query: str, k: int = TOP_K, method: str = "hybrid_bm25_first",
               use_doc_filter: bool = False) -> list[dict]:
        """Point d'entrée du pipeline : les k meilleurs chunks (doc, page, texte).
        Filtre par document désactivé par défaut : il fait baisser le rappel (voir retrieval_recall.md)."""
        doc_filter = detect_doc(query) if use_doc_filter else None
        ranker = {"bm25": self.rank_bm25, "embeddings": self.rank_embeddings, "hybrid": self.rank_hybrid,
                  "hybrid_bm25_first": self.rank_hybrid_bm25_first}[method]
        return [{k_: self.chunks[i][k_] for k_ in ("id", "doc", "page", "text")} for i in ranker(query, doc_filter)[:k]]


if __name__ == "__main__":
    question = " ".join(sys.argv[1:]) or "Quel est le code ISIN de BIOSYNEX ?"
    for r in Retriever().search(question, k=5):
        print(f"--- {r['id']} ---\n{r['text'][:300]}\n")
