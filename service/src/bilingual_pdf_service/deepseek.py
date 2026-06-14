from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Awaitable, Callable

import httpx

from .models import Doc2XPage, TranslationUnit

TranslationProgress = Callable[[int], Awaitable[None]]
TRANSLATABLE_TYPES = {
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


class TranslationCache:
    def __init__(self, data_dir: Path):
        self.connection = sqlite3.connect(
            data_dir / "translations.sqlite3", check_same_thread=False
        )
        with self.connection:
            self.connection.execute(
                """
                CREATE TABLE IF NOT EXISTS translations (
                    cache_key TEXT PRIMARY KEY,
                    translation TEXT NOT NULL
                )
                """
            )

    @staticmethod
    def key(model: str, text: str) -> str:
        return hashlib.sha256(f"{model}\0{text}".encode()).hexdigest()

    def get(self, model: str, text: str) -> str | None:
        row = self.connection.execute(
            "SELECT translation FROM translations WHERE cache_key = ?",
            (self.key(model, text),),
        ).fetchone()
        return row[0] if row else None

    def set(self, model: str, text: str, translation: str) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT OR REPLACE INTO translations VALUES (?, ?)",
                (self.key(model, text), translation),
            )


class DeepSeekClient:
    base_url = "https://api.deepseek.com/chat/completions"

    def __init__(
        self,
        api_key: str,
        model: str,
        cache: TranslationCache,
        timeout: int = 120,
    ):
        self.api_key = api_key
        self.model = model
        self.cache = cache
        self.timeout = timeout

    async def translate(
        self, pages: list[Doc2XPage], progress: TranslationProgress
    ) -> dict[str, str]:
        units = self._units(pages)
        translations: dict[str, str] = {}
        pending: list[TranslationUnit] = []
        for unit in units:
            cached = self.cache.get(self.model, unit.text)
            if cached is not None:
                translations[unit.id] = cached
            else:
                pending.append(unit)

        batches = self._batch(pending)
        for index, batch in enumerate(batches):
            translated = await self._translate_batch(batch)
            missing = [unit for unit in batch if not translated.get(unit.id)]
            for _attempt in range(3):
                if not missing:
                    break
                recovered = await self._translate_batch(missing)
                translated.update(recovered)
                missing = [unit for unit in missing if not translated.get(unit.id)]
            for unit in batch:
                value = translated.get(unit.id)
                if not value:
                    raise RuntimeError(f"DeepSeek omitted translation block {unit.id}")
                translations[unit.id] = value
                self.cache.set(self.model, unit.text, value)
            await progress(int((index + 1) / max(len(batches), 1) * 100))
        if not batches:
            await progress(100)
        return translations

    @staticmethod
    def _units(pages: list[Doc2XPage]) -> list[TranslationUnit]:
        units: list[TranslationUnit] = []
        for page in pages:
            for block in sorted(page.blocks, key=lambda b: b.reading_order):
                text = block.text.strip()
                if (
                    text
                    and block.type.lower() in TRANSLATABLE_TYPES
                    and len(text) > 1
                ):
                    units.append(
                        TranslationUnit(
                            id=block.id,
                            text=text,
                            type=block.type,
                            page_idx=page.page_idx,
                        )
                    )
        return units

    @staticmethod
    def _batch(
        units: list[TranslationUnit], max_chars: int = 7000
    ) -> list[list[TranslationUnit]]:
        result: list[list[TranslationUnit]] = []
        current: list[TranslationUnit] = []
        size = 0
        for unit in units:
            if current and size + len(unit.text) > max_chars:
                result.append(current)
                current, size = [], 0
            current.append(unit)
            size += len(unit.text)
        if current:
            result.append(current)
        return result

    async def _translate_batch(
        self, units: list[TranslationUnit]
    ) -> dict[str, str]:
        source = [unit.model_dump() for unit in units]
        prompt = (
            "Translate each academic English text block into concise Simplified "
            "Chinese. Preserve equations, citation markers, numbering, URLs, code, "
            "and proper nouns. Do not add explanations. Return a JSON object whose "
            "keys are exactly the input id values and values are translations.\n"
            + json.dumps(source, ensure_ascii=False)
        )
        body = {
            "model": self.model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are an expert academic translator. Maintain terminology "
                        "consistency across the supplied blocks."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            for attempt in range(5):
                try:
                    response = await client.post(
                        self.base_url, headers=headers, json=body
                    )
                except httpx.TransportError:
                    if attempt == 4:
                        raise
                    await asyncio.sleep(2**attempt)
                    continue
                if response.status_code == 429 or response.status_code >= 500:
                    if attempt == 4:
                        response.raise_for_status()
                    await asyncio.sleep(2**attempt)
                    continue
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                return self._normalize_response(json.loads(content))
        raise RuntimeError("DeepSeek request failed")

    @staticmethod
    def _normalize_response(payload: object) -> dict[str, str]:
        if isinstance(payload, dict):
            translations = payload.get("translations", payload)
            if isinstance(translations, dict):
                return {
                    str(key): str(value)
                    for key, value in translations.items()
                    if isinstance(value, str)
                }
            payload = translations

        if isinstance(payload, list):
            result: dict[str, str] = {}
            for item in payload:
                if not isinstance(item, dict):
                    continue
                block_id = item.get("id") or item.get("block_id")
                translation = (
                    item.get("translation")
                    or item.get("translated_text")
                    or item.get("text")
                )
                if block_id and isinstance(translation, str):
                    result[str(block_id)] = translation
            if result:
                return result

        raise RuntimeError("DeepSeek returned an unsupported JSON structure")
