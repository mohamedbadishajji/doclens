import re
from dataclasses import asdict, replace
from threading import Thread
from zlib import crc32

import pytest
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, SparseVector, VectorParams

import doclens
from doclens.chunker import piece_id
from doclens.index import DENSE_SIZE, FastEmbedder, FastReranker, Index, IndexBusy, open_client
from doclens.models import Piece


class FakeEmbedder:
    """Counts words: the same words give the same vectors."""

    def dense_query(self, text):
        vector = [0.0] * DENSE_SIZE
        for word in re.findall(r"\w+", text.lower()):
            vector[crc32(word.encode()) % DENSE_SIZE] += 1.0
        return vector

    def sparse_query(self, text):
        words = sorted({crc32(w.encode()) for w in re.findall(r"\w+", text.lower())})
        return SparseVector(indices=words, values=[1.0] * len(words))

    def dense(self, texts):
        return [self.dense_query(t) for t in texts]

    def sparse(self, texts):
        return [self.sparse_query(t) for t in texts]


class FakeReranker:
    """Scores a text by the last number in it."""

    def scores(self, query, texts):
        return [float((re.findall(r"\d+", t) or [0])[-1]) for t in texts]


def make_piece(n, kind="text", text=None):
    image = "figures/x.png" if kind == "figure" else None
    return Piece(
        piece_id("d", kind, n), "d", "d.pdf", n + 1, kind, text or f"plant {n}", "Growth", image
    )


@pytest.fixture
def index():
    return Index(QdrantClient(":memory:"), FakeEmbedder(), FakeReranker())


def test_search_returns_piece_with_all_fields(index):
    piece = make_piece(0, "figure")
    index.add([piece])
    assert index.search("plant") == [piece]


def test_adding_twice_does_not_duplicate(index):
    index.add([make_piece(0)])
    index.add([make_piece(0)])
    assert len(index.search("plant")) == 1


def test_reranker_decides_order_and_keeps_five(index):
    index.add([make_piece(n) for n in (3, 7, 0, 5, 1, 6, 2, 4)])
    assert [p.text for p in index.search("plant")] == [f"plant {n}" for n in (7, 6, 5, 4, 3)]


def test_figures_can_be_excluded(index):
    index.add([make_piece(0), make_piece(1, "figure")])
    assert [p.kind for p in index.search("plant", include_figures=False)] == ["text"]
    assert len(index.search("plant")) == 2


def test_empty_index_returns_nothing(index):
    assert index.search("plant") == []


def test_adding_nothing_is_allowed(index):
    index.add([])
    assert index.search("plant") == []


def test_heading_is_searchable(index):
    index.add([make_piece(n, text=f"words {n}") for n in range(40)])
    target = make_piece(99, text="nothing shared 999")
    target.heading = "Photosynthesis"
    index.add([target])
    assert index.search("photosynthesis")[0] == target


def test_saved_data_is_kept_and_usable_from_another_thread(tmp_path):
    """Scans run in a background thread, not the one that opened the data."""
    client = open_client(tmp_path)
    index = Index(client, FakeEmbedder(), FakeReranker())
    errors = []

    def add():
        try:
            index.add([make_piece(0)])
        except Exception as e:
            errors.append(e)

    thread = Thread(target=add)
    thread.start()
    thread.join()
    assert errors == []
    client.close()

    client = open_client(tmp_path)
    assert Index(client, FakeEmbedder(), FakeReranker()).search("plant") == [make_piece(0)]
    client.close()


def test_data_open_elsewhere_raises_index_busy(tmp_path):
    client = open_client(tmp_path)
    with pytest.raises(IndexBusy):
        open_client(tmp_path)
    client.close()


def old_collection(client, pieces):
    """The search data of an earlier version, made with another model."""
    client.create_collection("pieces", {"dense": VectorParams(size=4, distance=Distance.COSINE)})
    points = [PointStruct(id=p.id, vector={"dense": [1.0] * 4}, payload=asdict(p)) for p in pieces]
    client.upsert("pieces", points)


def test_search_data_of_another_model_is_rebuilt(tmp_path):
    """Without reading the PDFs or describing the charts again."""
    client = open_client(tmp_path)
    pieces = [make_piece(n) for n in range(150)] + [make_piece(200, "figure")]
    old_collection(client, pieces)
    index = Index(client, FakeEmbedder(), FakeReranker())
    assert index.search("plant 200")[0] == pieces[-1]
    [collection] = client.get_collections().collections
    assert client.count(collection.name).count == 151
    client.close()


def test_interrupted_rebuild_starts_again():
    class Broken(FakeEmbedder):
        def dense(self, texts):
            raise RuntimeError("no internet")

    client = QdrantClient(":memory:")
    old_collection(client, [make_piece(0)])
    with pytest.raises(RuntimeError):
        Index(client, Broken(), FakeReranker())
    assert Index(client, FakeEmbedder(), FakeReranker()).search("plant") == [make_piece(0)]


def test_keywords_match_without_accents():
    """People often type without accents, and some screenshots have none."""
    embedder = FastEmbedder(doclens.MODELS_DIR / "fastembed")
    assert embedder.sparse_query("Événement réservé") == embedder.sparse_query("evenement reserve")


TEXTS = {
    "en": [
        "Seedlings under red light reached 31 cm.",
        "The committee approved the annual travel budget.",
        "Qdrant stores vectors on disk.",
    ],
    "fr": [
        "Les semis sous lumière rouge ont atteint 31 cm.",
        "Le comité a approuvé le budget annuel des déplacements.",
        "Qdrant enregistre les vecteurs sur le disque.",
    ],
    "ar": [
        "بلغ طول الشتلات تحت الضوء الأحمر 31 سم.",
        "وافقت اللجنة على ميزانية السفر السنوية.",
        "يخزن Qdrant المتجهات على القرص.",
    ],
}


@pytest.fixture(scope="module")
def real_index():
    cache = doclens.MODELS_DIR / "fastembed"
    embedder, reranker = FastEmbedder(cache), FastReranker(cache)
    indexes = {}
    for language, texts in TEXTS.items():
        indexes[language] = Index(QdrantClient(":memory:"), embedder, reranker)
        indexes[language].add([make_piece(n, text=t) for n, t in enumerate(texts)])
    return indexes


@pytest.mark.live
@pytest.mark.parametrize(
    "question",
    [
        "How tall did the young plants get?",
        "Quelle hauteur les jeunes plantes ont-elles atteinte ?",
        "¿Qué altura alcanzaron las plantas jóvenes?",
        "ما هو الارتفاع الذي بلغته النباتات الصغيرة؟",
    ],
)
@pytest.mark.parametrize("language", ["en", "fr", "ar"])
def test_real_models_find_the_meaning_in_any_language(real_index, question, language):
    assert real_index[language].search(question)[0].text == TEXTS[language][0]


def test_removing_a_document_keeps_the_others(index):
    other = replace(make_piece(1), doc_id="other")
    index.add([make_piece(0), make_piece(2, "figure"), other])
    index.remove("d")
    assert index.search("plant") == [other]


def test_search_in_chosen_documents_only(index):
    others = [replace(make_piece(n), doc_id=f"other {n}") for n in (1, 2)]
    index.add([make_piece(9), make_piece(8, "figure"), *others])
    assert index.search("plant", doc_ids=["other 1"]) == others[:1]
    found = index.search("plant", include_figures=False, doc_ids=["d", "other 2"])
    assert [p.text for p in found] == ["plant 9", "plant 2"]
