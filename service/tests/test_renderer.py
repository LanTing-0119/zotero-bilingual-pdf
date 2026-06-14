from pathlib import Path

import fitz

from bilingual_pdf_service.models import Doc2XBlock, Doc2XPage
from bilingual_pdf_service.renderer import BilingualRenderer


def test_renders_side_by_side_searchable_pdf(tmp_path: Path) -> None:
    source_path = tmp_path / "source.pdf"
    output_path = tmp_path / "output.pdf"
    source = fitz.open()
    page = source.new_page(width=300, height=400)
    page.insert_text((30, 60), "A scientific title")
    source.save(source_path)
    source.close()

    parsed = Doc2XPage(
        page_idx=0,
        page_width=300,
        page_height=400,
        blocks=[
            Doc2XBlock(
                id="title",
                type="Title",
                text="A scientific title",
                bbox=[20, 30, 280, 90],
            )
        ],
    )
    BilingualRenderer().render(
        source_path, output_path, [parsed], {"title": "科学标题"}
    )

    result = fitz.open(output_path)
    assert result.page_count == 1
    assert result[0].rect.width == 612
    assert "科学标题" in result[0].get_text()
    result.close()


def test_long_translation_flows_to_continuation_page(tmp_path: Path) -> None:
    source_path = tmp_path / "source.pdf"
    output_path = tmp_path / "output.pdf"
    source = fitz.open()
    source.new_page(width=300, height=400)
    source.save(source_path)
    source.close()
    parsed = Doc2XPage(
        page_idx=0,
        page_width=300,
        page_height=400,
        blocks=[
            Doc2XBlock(
                id="body",
                type="Text",
                text="body",
                bbox=[20, 20, 280, 40],
            )
        ],
    )
    translation = ("这是不能截断的长译文。" * 500) + "最终标记"

    BilingualRenderer().render(
        source_path, output_path, [parsed], {"body": translation}
    )

    result = fitz.open(output_path)
    assert result.page_count > 1
    assert "最终标记" in "".join(page.get_text() for page in result)
    result.close()
