"""Build a small PDF with known text, one table and one chart."""

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Image as PdfImage
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

PARAGRAPH = (
    "The trial measured how quickly tomato seedlings grow under three kinds of light. "
    "Each group had forty plants, which were watered every morning and measured once a week. "
    "Seedlings under red light grew fastest, and those in shade grew slowest."
)
ROWS = [["Light", "Plants", "Height"], ["Red", "40", "31 cm"], ["Shade", "40", "12 cm"]]


def _bar_chart() -> BytesIO:
    image = Image.new("RGB", (900, 600), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=28)
    draw.text((280, 15), "Height by light (cm)", fill="black", font=font)
    draw.line([(100, 70), (100, 520), (860, 520)], fill="black", width=4)
    for i, (name, value) in enumerate([("Red", 31), ("Blue", 24), ("Shade", 12)]):
        left = 170 + i * 230
        top = 520 - value * 13
        draw.rectangle([left, top, left + 140, 520], fill="steelblue")
        draw.text((left + 50, top - 36), str(value), fill="black", font=font)
        draw.text((left + 35, 535), name, fill="black", font=font)
    png = BytesIO()
    image.save(png, "PNG")
    png.seek(0)
    return png


def make_pdf(path: Path, password: str | None = None) -> Path:
    styles = getSampleStyleSheet()
    table = Table(ROWS, colWidths=110)
    table.setStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)])
    SimpleDocTemplate(str(path), pagesize=A4, encrypt=password).build(
        [
            Paragraph("Growth of seedlings", styles["Heading1"]),
            Paragraph(PARAGRAPH, styles["BodyText"]),
            PageBreak(),
            Paragraph("The table lists the mean height of each group.", styles["BodyText"]),
            Spacer(1, 20),
            table,
            Spacer(1, 50),
            PdfImage(_bar_chart(), width=390, height=260),
        ]
    )
    return path
