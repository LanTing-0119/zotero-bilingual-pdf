from pathlib import Path

import pytest

from bilingual_pdf_service.deepseek import DeepSeekClient, TranslationCache
from bilingual_pdf_service.models import Doc2XBlock, Doc2XPage


def test_normalizes_translation_object() -> None:
    assert DeepSeekClient._normalize_response({"b1": "译文"}) == {"b1": "译文"}


def test_normalizes_translation_list() -> None:
    assert DeepSeekClient._normalize_response(
        [
            {"id": "b1", "translation": "第一段"},
            {"block_id": "b2", "translated_text": "第二段"},
        ]
    ) == {"b1": "第一段", "b2": "第二段"}


def test_normalizes_wrapped_translation_object() -> None:
    assert DeepSeekClient._normalize_response(
        {"translations": {"b1": "译文"}}
    ) == {"b1": "译文"}


@pytest.mark.asyncio
async def test_retries_only_missing_translation_blocks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = DeepSeekClient("key", "model", TranslationCache(tmp_path))
    calls: list[list[str]] = []

    async def translate_batch(units):
        ids = [unit.id for unit in units]
        calls.append(ids)
        if ids == ["b1", "b2"]:
            return {"b1": "第一段"}
        return {"b2": "第二段"}

    monkeypatch.setattr(client, "_translate_batch", translate_batch)
    page = Doc2XPage(
        page_idx=0,
        page_width=100,
        page_height=100,
        blocks=[
            Doc2XBlock(id="b1", type="Text", text="First", reading_order=1),
            Doc2XBlock(id="b2", type="Text", text="Second", reading_order=2),
        ],
    )

    async def progress(_value: int) -> None:
        return None

    result = await client.translate([page], progress)

    assert result == {"b1": "第一段", "b2": "第二段"}
    assert calls == [["b1", "b2"], ["b2"]]
