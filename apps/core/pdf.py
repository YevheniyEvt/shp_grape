"""PDF documents with Cyrillic text (fpdf2, no system libraries needed)."""

from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.fonts import FontFace

FONTS_DIR = Path(__file__).resolve().parent / "fonts"
FONT = "DejaVu"
HEADING_FILL = (236, 228, 243)


class Document(FPDF):
    """An A4 document with the embedded DejaVu Sans font and page numbers."""

    def __init__(self) -> None:
        super().__init__(format="A4")
        self.add_font(FONT, "", FONTS_DIR / "DejaVuSans.ttf")
        self.add_font(FONT, "B", FONTS_DIR / "DejaVuSans-Bold.ttf")
        self.set_auto_page_break(auto=True, margin=15)
        self.set_font(FONT, size=10)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(FONT, size=8)
        self.cell(0, 8, str(self.page_no()), align="C")

    def title_line(self, text: str, size: int = 15) -> None:
        self.set_font(FONT, "B", size)
        self.line_text(text, height=size * 0.55)
        self.set_font(FONT, size=10)

    def line_text(self, text: str, height: float = 6) -> None:
        self.multi_cell(0, height, text, new_x="LMARGIN", new_y="NEXT", align="L")

    def grid(
        self, headers: list[str], rows: list[list[Any]], widths: list[int], aligns: list[str]
    ) -> None:
        """A table whose heading repeats on every page."""
        self.ln(2)
        with self.table(
            col_widths=tuple(widths),
            text_align=tuple(aligns),
            line_height=6,
            headings_style=FontFace(emphasis="BOLD", fill_color=HEADING_FILL),
        ) as table:
            for values in (headers, *rows):
                row = table.row()
                for value in values:
                    row.cell(str(value))
        self.ln(3)

    def to_bytes(self) -> bytes:
        return bytes(self.output())
