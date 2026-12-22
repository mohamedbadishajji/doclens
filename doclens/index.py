"""Hybrid search: meaning and keyword vectors in Qdrant, then re-ranking."""

import logging
import unicodedata
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from threading import Lock
from typing import Protocol

from qdrant_client import QdrantClient, models
from qdrant_client.models import SparseVector

from doclens.models import Piece

log = logging.getLogger(__name__)

# Both models know about 100 languages, and match a question to a text in another language.
DENSE_MODEL, DENSE_SIZE = "embeddinggemma-300m-q8", 768  # added to FastEmbed below
DENSE_SOURCE = "onnx-community/embeddinggemma-300m-ONNX"
RERANK_MODEL = "BAAI/bge-reranker-v2-m3-int8"
# Change this name with the embedding model. Older search data is then rebuilt.
COLLECTION = "pieces-embeddinggemma-300m"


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
        for collection in client.get_collections().collections:
            if collection.name != COLLECTION:
                self._rebuild_from(collection.name)

    def _rebuild_from(self, old: str) -> None:
        """Take over the pieces indexed with another model. `old` is deleted only at the end."""
        log.warning("Updating the search data for a new language model. This can take minutes.")
        start = None
        while True:
            records, start = self._client.scroll(old, limit=64, offset=start, with_payload=True)
            self.add([Piece(**record.payload) for record in records])
            if start is None:
                break
        self._client.delete_collection(old)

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

    def remove(self, doc_id: str) -> None:
        its_pieces = models.FieldCondition(key="doc_id", match=models.MatchValue(value=doc_id))
        with self._lock:
            self._client.delete(COLLECTION, models.Filter(must=[its_pieces]))

    def search(
        self,
        question: str,
        include_figures: bool = True,
        retrieve: int = 30,
        keep: int = 5,
        doc_ids: list[str] | None = None,
    ) -> list[Piece]:
        """The best pieces for a question, from all documents or only from `doc_ids`."""
        dense = self._embedder.dense_query(question)
        sparse = self._embedder.sparse_query(question)
        figure = models.FieldCondition(key="kind", match=models.MatchValue(value="figure"))
        chosen = models.FieldCondition(key="doc_id", match=models.MatchAny(any=doc_ids or []))
        where = models.Filter(
            must=None if doc_ids is None else [chosen],
            must_not=None if include_figures else [figure],
        )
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
            from fastembed.common.model_description import ModelSource, PoolingType

            if DENSE_MODEL not in {m["model"] for m in TextEmbedding.list_supported_models()}:
                # FastEmbed knows only the full version, a download four times as large.
                TextEmbedding.add_custom_model(
                    DENSE_MODEL,
                    pooling=PoolingType.DISABLED,  # the model does it itself
                    normalization=True,
                    sources=ModelSource(hf=DENSE_SOURCE),
                    dim=DENSE_SIZE,
                    model_file="onnx/model_quantized.onnx",
                    additional_files=["onnx/model_quantized.onnx_data"],
                    output_name="sentence_embedding",
                )
            return TextEmbedding(DENSE_MODEL, cache_dir=str(cache_dir))

        def load_sparse():
            from fastembed import SparseTextEmbedding

            # Word endings differ by language, so words are matched as they are written.
            return SparseTextEmbedding(
                "Qdrant/bm25", cache_dir=str(cache_dir), disable_stemmer=True
            )

        self._dense = _LoadOnce(load_dense)
        self._sparse = _LoadOnce(load_sparse)

    def dense(self, texts: list[str]) -> list[list[float]]:
        # The model was trained with these exact words before each text and question.
        texts = [f"title: none | text: {text}" for text in texts]
        return [v.tolist() for v in self._dense().embed(texts, batch_size=4)]

    def sparse(self, texts: list[str]) -> list[SparseVector]:
        return [_sparse_vector(v) for v in self._sparse().embed([_no_accents(t) for t in texts])]

    def dense_query(self, text: str) -> list[float]:
        return next(iter(self._dense().query_embed(f"task: search result | query: {text}"))).tolist()

    def sparse_query(self, text: str) -> SparseVector:
        return _sparse_vector(next(iter(self._sparse().query_embed(_no_accents(text)))))


class FastReranker:
    """Local re-ranking model, downloaded to `cache_dir` on first use."""

    def __init__(self, cache_dir: Path):
        def load():
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            return TextCrossEncoder(RERANK_MODEL, cache_dir=str(cache_dir))

        self._model = _LoadOnce(load)

    def scores(self, query: str, texts: list[str]) -> list[float]:
        return list(self._model().rerank(query, texts, batch_size=8))


def _no_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _sparse_vector(v) -> SparseVector:
    return SparseVector(indices=v.indices.tolist(), values=v.values.tolist())
