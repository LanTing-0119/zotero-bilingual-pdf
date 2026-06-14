from __future__ import annotations

import html
from pathlib import Path

import fitz

from .models import Doc2XBlock, Doc2XPage

PAGE_GAP = 12
MIN_FONT_SIZE = 5.5
TEXT_TYPES = {
    "text",
    "title",
    "sectionheader",
    "paragraph",
    "caption",
    "footnote",
    "footnotegroup",
    "list",
    "listitem",
    "tablecell",
}


class BilingualRenderer:
    def render(
        self,
        source_path: Path,
        output_path: Path,
        pages: list[Doc2XPage],
        translations: dict[str, str],
    ) -> None:
        source = fitz.open(source_path)
        if source.needs_pass:
            raise ValueError("Password-protected PDFs are not supported")
        output = fitz.open()
        page_map = {page.page_idx: page for page in pages}

        for index, original in enumerate(source):
            rect = original.rect
            target = output.new_page(
                width=rect.width * 2 + PAGE_GAP, height=rect.height
            )
            left = fitz.Rect(0, 0, rect.width, rect.height)
            right = fitz.Rect(rect.width + PAGE_GAP, 0, rect.width * 2 + PAGE_GAP, rect.height)
            target.show_pdf_page(left, source, index)
            target.show_pdf_page(right, source, index)
            parsed = page_map.get(index)
            if parsed:
                overflow = self._draw_translations(
                    target, right, parsed, translations
                )
                if overflow:
                    self._draw_continuation_pages(
                        output, rect, index, overflow
                    )

        output.set_metadata(
            {
                **source.metadata,
                "title": f"{source.metadata.get('title', '')} - Chinese bilingual",
                "producer": "Zotero Bilingual PDF",
            }
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output.save(output_path, garbage=4, deflate=True)
        output.close()
        source.close()

    def _draw_translations(
        self,
        target: fitz.Page,
        right_page: fitz.Rect,
        parsed: Doc2XPage,
        translations: dict[str, str],
    ) -> list[tuple[str, str]]:
        scale_x = right_page.width / max(parsed.page_width, 1)
        scale_y = right_page.height / max(parsed.page_height, 1)
        overflow: list[tuple[str, str]] = []
        for block in sorted(parsed.blocks, key=lambda item: item.reading_order):
            translated = translations.get(block.id)
            if not translated or block.type.lower() not in TEXT_TYPES:
                continue
            rect = self._block_rect(block, right_page, scale_x, scale_y)
            if rect.is_empty or rect.width < 4 or rect.height < 4:
                continue
            target.draw_rect(rect, color=None, fill=(1, 1, 1), overlay=True)
            if not self._insert_fitted_text(
                target, rect, translated, block.type
            ):
                overflow.append((block.id, translated))
                target.insert_htmlbox(
                    rect,
                    "<div style='font-family:sans-serif;font-size:6pt;"
                    "color:#666'>译文见本页后的续页</div>",
                    overlay=True,
                )
        return overflow

    def _draw_continuation_pages(
        self,
        output: fitz.Document,
        source_rect: fitz.Rect,
        source_page_index: int,
        overflow: list[tuple[str, str]],
    ) -> None:
        content = "\n\n".join(text for _, text in overflow)
        right = fitz.Rect(
            source_rect.width + PAGE_GAP + 28,
            34,
            source_rect.width * 2 + PAGE_GAP - 28,
            source_rect.height - 34,
        )
        area_capacity = max(int(right.width * right.height / 70), 300)
        chunks = self._split_text(content, area_capacity)
        total = len(chunks)
        for sequence, chunk in enumerate(chunks, 1):
            page = output.new_page(
                width=source_rect.width * 2 + PAGE_GAP,
                height=source_rect.height,
            )
            page.insert_text(
                (28, 42),
                f"Translation continuation for source page {source_page_index + 1}",
                fontsize=9,
                color=(0.35, 0.35, 0.35),
            )
            page.insert_text(
                (source_rect.width + PAGE_GAP + 28, 24),
                f"译文续页 {sequence}/{total}",
                fontsize=10,
                color=(0.25, 0.25, 0.25),
            )
            spare, _ = page.insert_htmlbox(
                right,
                "<div style='font-family:sans-serif;font-size:9pt;"
                "line-height:1.35'>"
                + html.escape(chunk).replace("\n", "<br>")
                + "</div>",
                scale_low=0.7,
                overlay=True,
            )
            if spare < 0:
                raise RuntimeError(
                    "Translation continuation text could not be placed"
                )

    @staticmethod
    def _split_text(text: str, target_chars: int) -> list[str]:
        chunks: list[str] = []
        remaining = text.strip()
        while remaining:
            if len(remaining) <= target_chars:
                chunks.append(remaining)
                break
            split_at = max(
                remaining.rfind("\n", 0, target_chars),
                remaining.rfind("。", 0, target_chars) + 1,
                remaining.rfind(". ", 0, target_chars) + 1,
            )
            if split_at < target_chars // 2:
                split_at = target_chars
            chunks.append(remaining[:split_at].strip())
            remaining = remaining[split_at:].strip()
        return chunks or [""]

    @staticmethod
    def _block_rect(
        block: Doc2XBlock, page: fitz.Rect, scale_x: float, scale_y: float
    ) -> fitz.Rect:
        if len(block.bbox) != 4:
            return fitz.Rect()
        x1, y1, x2, y2 = block.bbox
        padding = 1.2
        return fitz.Rect(
            page.x0 + x1 * scale_x - padding,
            y1 * scale_y - padding,
            page.x0 + x2 * scale_x + padding,
            y2 * scale_y + padding,
        ) & page

    @staticmethod
    def _insert_fitted_text(
        page: fitz.Page, rect: fitz.Rect, text: str, block_type: str
    ) -> bool:
        initial = min(14.0 if block_type.lower() == "title" else 10.5, rect.height * 0.7)
        font_size = max(initial, MIN_FONT_SIZE)
        css_weight = "font-weight:bold;" if block_type.lower() in {"title", "sectionheader"} else ""
        escaped = html.escape(text).replace("\n", "<br>")
        while font_size >= MIN_FONT_SIZE:
            spare, _ = page.insert_htmlbox(
                rect,
                f"<div style='font-family:sans-serif;font-size:{font_size}pt;"
                f"line-height:1.15;{css_weight}'>{escaped}</div>",
                scale_low=1,
                overlay=True,
            )
            if spare >= 0:
                return True
            font_size -= 0.5
        spare, _ = page.insert_htmlbox(
            rect,
            f"<div style='font-family:sans-serif;font-size:{MIN_FONT_SIZE}pt;"
            f"line-height:1.05'>{escaped}</div>",
            scale_low=0.65,
            overlay=True,
        )
        return spare >= 0
