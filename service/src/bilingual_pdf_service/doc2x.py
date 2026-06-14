from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from .models import Doc2XBlock, Doc2XPage

ProgressCallback = Callable[[int, str | None], Awaitable[None]]


class ProviderError(RuntimeError):
    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class Doc2XClient:
    base_url = "https://v2.doc2x.noedgeai.com"

    def __init__(self, api_key: str, timeout: int = 120):
        self.api_key = api_key
        self.timeout = httpx.Timeout(timeout, connect=30)

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    async def parse(
        self, source: Path, progress: ProgressCallback
    ) -> list[Doc2XPage]:
        async with httpx.AsyncClient(timeout=self.timeout, follow_redirects=True) as client:
            payload = await self._request_json(
                client,
                "POST",
                "/api/v2/parse/preupload",
                headers=self.headers,
                json={"model": "v3-2026"},
            )
            data = payload["data"]
            uid, upload_url = data["uid"], data["url"]
            await progress(5, uid)

            # AsyncClient rejects a synchronous file iterator. Read outside the
            # event loop and send bytes so the OSS PUT remains fully async.
            pdf_bytes = await asyncio.to_thread(source.read_bytes)
            response = await client.put(
                upload_url,
                content=pdf_bytes,
                headers={"Content-Type": "application/pdf"},
            )
            if response.status_code not in {200, 201, 204}:
                raise ProviderError(
                    f"Doc2X upload failed with HTTP {response.status_code}",
                    retryable=response.status_code >= 500,
                )
            await progress(10, uid)

            delay = 2.0
            while True:
                payload = await self._request_json(
                    client,
                    "GET",
                    "/api/v2/parse/status",
                    headers=self.headers,
                    params={"uid": uid},
                )
                status_data = payload["data"]
                status = status_data.get("status")
                if status == "success":
                    await progress(100, uid)
                    return self._normalize_pages(status_data["result"].get("pages", []))
                if status == "failed":
                    detail = status_data.get("detail") or "Doc2X parse failed"
                    code = status_data.get("code", "")
                    retryable = code in {
                        "parse_task_limit_exceeded",
                        "parse_concurrency_limit",
                        "parse_error",
                        "parse_create_task_error",
                        "parse_timeout",
                    }
                    raise ProviderError(str(detail), retryable=retryable)
                await progress(int(status_data.get("progress", 0)), uid)
                await asyncio.sleep(delay)
                delay = min(delay * 1.15, 5.0)

    async def _request_json(
        self, client: httpx.AsyncClient, method: str, path: str, **kwargs: Any
    ) -> dict[str, Any]:
        for attempt in range(5):
            try:
                response = await client.request(method, self.base_url + path, **kwargs)
            except httpx.TransportError as exc:
                if attempt == 4:
                    raise ProviderError(f"Doc2X network error: {exc}", True) from exc
                await asyncio.sleep(2**attempt)
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt == 4:
                    raise ProviderError(
                        f"Doc2X HTTP {response.status_code}", retryable=True
                    )
                await asyncio.sleep(2**attempt)
                continue
            if response.status_code >= 400:
                raise ProviderError(f"Doc2X HTTP {response.status_code}")
            payload = response.json()
            if payload.get("code") != "success":
                code = str(payload.get("code", "unknown_error"))
                retryable = code in {
                    "parse_task_limit_exceeded",
                    "parse_concurrency_limit",
                    "parse_error",
                    "parse_create_task_error",
                }
                raise ProviderError(f"Doc2X error: {code}", retryable)
            return payload
        raise ProviderError("Doc2X request failed", True)

    @staticmethod
    def _normalize_pages(raw_pages: list[dict[str, Any]]) -> list[Doc2XPage]:
        pages: list[Doc2XPage] = []
        for raw in raw_pages:
            raw_blocks = raw.get("layout", {}).get("blocks", [])
            blocks = []
            for block in raw_blocks:
                try:
                    blocks.append(Doc2XBlock.model_validate(block))
                except ValueError:
                    continue
            pages.append(
                Doc2XPage(
                    page_idx=int(raw.get("page_idx", len(pages))),
                    page_width=float(raw.get("page_width", 1)),
                    page_height=float(raw.get("page_height", 1)),
                    md=str(raw.get("md", "")),
                    score=raw.get("score"),
                    blocks=blocks,
                )
            )
        return sorted(pages, key=lambda page: page.page_idx)
