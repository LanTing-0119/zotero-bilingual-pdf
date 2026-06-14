from pathlib import Path

import httpx
import pytest

from bilingual_pdf_service.doc2x import Doc2XClient


def test_normalizes_v3_layout_blocks() -> None:
    pages = Doc2XClient._normalize_pages(
        [
            {
                "page_idx": 0,
                "page_width": 1000,
                "page_height": 2000,
                "md": "# Title",
                "layout": {
                    "blocks": [
                        {
                            "id": "blk_p0_1",
                            "type": "Title",
                            "text": "Title",
                            "bbox": [10, 20, 500, 100],
                            "reading_order": 1,
                        }
                    ]
                },
            }
        ]
    )

    assert pages[0].blocks[0].id == "blk_p0_1"
    assert pages[0].blocks[0].bbox == [10.0, 20.0, 500.0, 100.0]


@pytest.mark.asyncio
async def test_upload_uses_async_compatible_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-test")
    uploads: list[bytes] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/preupload"):
            return httpx.Response(
                200,
                json={
                    "code": "success",
                    "data": {"uid": "u1", "url": "https://upload.test/file"},
                },
            )
        if request.url.host == "upload.test":
            uploads.append(await request.aread())
            return httpx.Response(200)
        return httpx.Response(
            200,
            json={
                "code": "success",
                "data": {
                    "status": "success",
                    "result": {"pages": []},
                },
            },
        )

    original_init = httpx.AsyncClient.__init__

    def patched_init(client_self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        original_init(client_self, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "__init__", patched_init)

    async def progress(_value: int, _uid: str | None) -> None:
        return None

    await Doc2XClient("key").parse(pdf, progress)
    assert uploads == [b"%PDF-test"]
