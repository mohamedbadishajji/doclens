"""Read the text, tables and figures of a PDF with Docling."""

from functools import lru_cache
from io import BytesIO
from pathlib import Path

import pypdfium2

from doclens.models import Block, Extracted, Figure


class ReadError(Exception):
    """The PDF cannot be read. The message is shown to the user."""


def read_pdf(path: Path) -> Extracted:
    from docling.datamodel.base_models import ConversionStatus

    _check_opens(path)
    converter = _converter()
    try:
        result = converter.convert(path)
    except Exception as e:
        raise ReadError(f"The PDF could not be read: {e}") from e
    if result.status != ConversionStatus.SUCCESS:
        raise ReadError("Some pages of the PDF could not be read.")
    try:
        return _extract(result.document)
    except Exception as e:
        raise ReadError(f"The PDF's contents could not be read: {e}") from e


def _check_opens(path: Path) -> None:
    """Explain the common problems plainly, before the slow models are loaded."""
    try:
        pypdfium2.PdfDocument(path).close()
    except pypdfium2.PdfiumError as e:
        if e.err_code == pypdfium2.raw.FPDF_ERR_PASSWORD:
            raise ReadError("The PDF is protected by a password.") from e
        raise ReadError("The file is damaged or is not a valid PDF.") from e


@lru_cache(maxsize=1)
def _converter():
    """Load Docling once. It is slow to import and downloads its models on first use.

    A failure here, such as no internet, is not the PDF's fault, so it is not a ReadError.
    """
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(generate_picture_images=True, images_scale=2)
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    converter.initialize_pipeline(InputFormat.PDF)
    return converter


def _extract(document) -> Extracted:
    from docling_core.types.doc import PictureItem, SectionHeaderItem, TableItem, TextItem, TitleItem

    blocks: list[Block] = []
    figures: list[Figure] = []
    heading = ""
    for item, _ in document.iterate_items():
        if isinstance(item, (TitleItem, SectionHeaderItem)):
            heading = item.text
            continue
        if not getattr(item, "prov", None):
            continue
        page = item.prov[0].page_no
        if isinstance(item, TableItem):
            caption = item.caption_text(document)
            table = item.export_to_markdown(doc=document)
            blocks.append(Block("table", f"{caption}\n\n{table}".strip(), page, heading))
        elif isinstance(item, PictureItem):
            image = item.get_image(document)
            if image is not None:
                png = BytesIO()
                image.save(png, "PNG")
                caption = item.caption_text(document)
                figures.append(Figure(page, png.getvalue(), caption, image.width, image.height))
        elif isinstance(item, TextItem) and item.text.strip():
            blocks.append(Block("text", item.text, page, heading))
    return Extracted(blocks, figures)
