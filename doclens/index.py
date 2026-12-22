"""Hybrid search: meaning and keyword vectors in Qdrant, then re-ranking."""

from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from threading import Lock
from typing import Protocol

from qdrant_client import QdrantClient, models
from qdrant_client.models import SparseVector

from doclens.models import Piece

COLLECTION = "pieces"
DENSE_SIZE = 384


class IndexBusy(Exception):
    """Another program has the search data open."""


class Embedder(Protocol):
    def dense(self, texts: list[str]) -> list[list[float]]: ...
    def sparse(self, texts: list[str]) -> list[SparseVector]: ...
    def dense_query(self, text: str) -> list[float]: ...
    def sparse_query(self, text: str) -> SparseVector: ...


class Reranker(Protocol):
    def scores(self, query: str, texts: list[str]) -> list[float]: ...


def open_client(data_dir: Path) -> QdrantClient:
    path = data_dir / "qdrant"
    path.mkdir(parents=True, exist_ok=True)
    try:
        return QdrantClient(path=str(path))
    except RuntimeError as e:
        if "already accessed" in str(e):
            raise IndexBusy(str(e)) from e
        raise


class Index:
    def __init__(self, client: QdrantClient, embedder: Embedder, reranker: Reranker):
        self._client = client
        self._embedder = embedder
        self._reranker = reranker
        self._lock = Lock()  # the built-in Qdrant is not safe to use from two threads at once
        if not client.collection_exists(COLLECTION):
            client.create_collection(
                COLLECTION,
                vectors_config={
                    "dense": models.VectorParams(
                        size=DENSE_SIZE, distance=models.Distance.COSINE
                    )
                },
                sparse_vectors_config={
                    "sparse": models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            )

    def add(self, pieces: list[Piece]) -> None:
        if not pieces:
            return
        texts = [_search_text(p) for p in pieces]
        points = [
            models.PointStruct(
                id=piece.id, vector={"dense": dense, "sparse": sparse}, payload=asdict(piece)
            )
            for piece, dense, sparse in zip(
                pieces, self._embedder.dense(texts), self._embedder.sparse(texts), strict=True
            )
        ]
        with self._lock:
            self._client.upsert(COLLECTION, points)

    def search(
        self, question: str, include_figures: bool = True, retrieve: int = 30, keep: int = 5
    ) -> list[Piece]:
        dense = self._embedder.dense_query(question)
        sparse = self._embedder.sparse_query(question)
        no_figures = models.Filter(
            must_not=[
                models.FieldCondition(key="kind", match=models.MatchValue(value="figure"))
            ]
        )
        where = None if include_figures else no_figures
        with self._lock:
            found = self._client.query_points(
                COLLECTION,
                prefetch=[
                    models.Prefetch(query=dense, using="dense", filter=where, limit=retrieve),
                    models.Prefetch(query=sparse, using="sparse", filter=where, limit=retrieve),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=retrieve,
                with_payload=True,
            ).points
        if not found:
            return []
        pieces = [Piece(**point.payload) for point in found]
        scores = self._reranker.scores(question, [_search_text(p) for p in pieces])
        ranked = sorted(zip(scores, pieces, strict=True), key=lambda pair: pair[0], reverse=True)
        return [piece for _, piece in ranked[:keep]]


def _search_text(piece: Piece) -> str:
    return f"{piece.heading}\n{piece.text}"


class _LoadOnce:
    """Load a model on first use, and only once even if two threads ask together."""

    def __init__(self, load: Callable):
        self._load = load
        self._lock = Lock()
        self._model = None

    def __call__(self):
        with self._lock:
            if self._model is None:
                self._model = self._load()
            return self._model


class FastEmbedder:
    """Local embedding models, downloaded to `cache_dir` on first use."""

    def __init__(self, cache_dir: Path):
        def load_dense():
            from fastembed import TextEmbedding

            return TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=str(cache_dir))

        def load_sparse():
            from fastembed import SparseTextEmbedding

            return SparseTextEmbedding("Qdrant/bm25", cache_dir=str(cache_dir))

        self._dense = _LoadOnce(load_dense)
        self._sparse = _LoadOnce(load_sparse)

    def dense(self, texts: list[str]) -> list[list[float]]:
        return [v.tolist() for v in self._dense().embed(texts, batch_size=16)]

    def sparse(self, texts: list[str]) -> list[SparseVector]:
        return [_sparse_vector(v) for v in self._sparse().embed(texts)]

    def dense_query(self, text: str) -> list[float]:
        return next(iter(self._dense().query_embed(text))).tolist()

    def sparse_query(self, text: str) -> SparseVector:
        return _sparse_vector(next(iter(self._sparse().query_embed(text))))


class FastReranker:
    """Local re-ranking model, downloaded to `cache_dir` on first use."""

    def __init__(self, cache_dir: Path):
        def load():
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            return TextCrossEncoder("BAAI/bge-reranker-base", cache_dir=str(cache_dir))

        self._model = _LoadOnce(load)

    def scores(self, query: str, texts: list[str]) -> list[float]:
        return list(self._model().rerank(query, texts, batch_size=8))


def _sparse_vector(v) -> SparseVector:
    return SparseVector(indices=v.indices.tolist(), values=v.values.tolist())
