import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from docling.datamodel.base_models import ConversionStatus

from doclens.reader import ReadError, read_pdf
from tests.make_pdf import make_pdf


@pytest.mark.live
def test_reads_text_table_and_figure(tmp_path):
    extracted = read_pdf(make_pdf(tmp_path / "seedlings.pdf"))

    page_1 = [b for b in extracted.blocks if b.page == 1]
    assert any("tomato seedlings" in b.text for b in page_1)
    assert {b.heading for b in page_1} == {"Growth of seedlings"}

    [table] = [b for b in extracted.blocks if b.kind == "table"]
    assert table.page == 2
    assert "31 cm" in table.text and "|" in table.text

    [figure] = extracted.figures
    assert figure.page == 2
    assert figure.png.startswith(b"\x89PNG")
    assert figure.width > 100 and figure.height > 100


def test_corrupt_file_raises_read_error(tmp_path):
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"not a pdf")
    with pytest.raises(ReadError, match="not a valid PDF"):
        read_pdf(path)


def test_password_protected_file_raises_read_error(tmp_path):
    path = make_pdf(tmp_path / "locked.pdf", password="secret")
    with pytest.raises(ReadError, match="password"):
        read_pdf(path)


def test_models_are_kept_in_the_project():
    models = Path(__file__).parent.parent / "data" / "models"
    assert Path(os.environ["HF_HOME"]).is_relative_to(models)
    assert Path(os.environ["DOCLING_CACHE_DIR"]).is_relative_to(models)


def test_partly_read_file_raises_read_error(tmp_path, monkeypatch):
    """Missing pages must be reported, not silently left out of answers."""

    class PartialConverter:
        def convert(self, path):
            return SimpleNamespace(status=ConversionStatus.PARTIAL_SUCCESS, document=None)

    monkeypatch.setattr("doclens.reader._converter", PartialConverter)
    with pytest.raises(ReadError, match="Some pages"):
        read_pdf(make_pdf(tmp_path / "seedlings.pdf"))


def test_model_downloads_can_resume():
    """The plain download method continues a broken download instead of starting over."""
    assert os.environ["HF_HUB_DISABLE_XET"] == "1"


def test_unusable_contents_raise_read_error(tmp_path, monkeypatch):
    class BrokenConverter:
        def convert(self, path):
            return SimpleNamespace(status=ConversionStatus.SUCCESS, document=None)

    monkeypatch.setattr("doclens.reader._converter", BrokenConverter)
    with pytest.raises(ReadError, match="could not be read"):
        read_pdf(make_pdf(tmp_path / "seedlings.pdf"))
