from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path

from .models import ConfigUpdate, ConfigView

KEYCHAIN_SERVICE = "com.zotero-bilingual-pdf.service"
DOC2X_ACCOUNT = "doc2x-api-key"
DEEPSEEK_ACCOUNT = "deepseek-api-key"


class SecretStore:
    def get(self, account: str) -> str | None:
        env_name = {
            DOC2X_ACCOUNT: "DOC2X_API_KEY",
            DEEPSEEK_ACCOUNT: "DEEPSEEK_API_KEY",
        }[account]
        if value := os.environ.get(env_name):
            return value
        result = subprocess.run(
            [
                "security",
                "find-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                account,
                "-w",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else None

    def set(self, account: str, value: str) -> None:
        subprocess.run(
            [
                "security",
                "add-generic-password",
                "-U",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                account,
                "-w",
                value,
            ],
            check=True,
            capture_output=True,
            text=True,
        )


@dataclass
class ServiceConfig:
    deepseek_model: str = "deepseek-chat"
    request_timeout_seconds: int = 120
    output_suffix: str = "_zh-bilingual"


class ConfigManager:
    def __init__(self, data_dir: Path, secrets: SecretStore | None = None):
        self.path = data_dir / "config.json"
        self.secrets = secrets or SecretStore()
        self.value = self._load()

    def _load(self) -> ServiceConfig:
        if not self.path.exists():
            return ServiceConfig()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            allowed = ServiceConfig.__annotations__
            return ServiceConfig(**{k: v for k, v in payload.items() if k in allowed})
        except (OSError, ValueError, TypeError):
            return ServiceConfig()

    def update(self, update: ConfigUpdate) -> ConfigView:
        if update.doc2x_api_key:
            self.secrets.set(DOC2X_ACCOUNT, update.doc2x_api_key)
        if update.deepseek_api_key:
            self.secrets.set(DEEPSEEK_ACCOUNT, update.deepseek_api_key)
        for name in ("deepseek_model", "request_timeout_seconds", "output_suffix"):
            value = getattr(update, name)
            if value is not None:
                setattr(self.value, name, value)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(asdict(self.value), indent=2, ensure_ascii=True),
            encoding="utf-8",
        )
        return self.view()

    def view(self) -> ConfigView:
        doc2x = bool(self.secrets.get(DOC2X_ACCOUNT))
        deepseek = bool(self.secrets.get(DEEPSEEK_ACCOUNT))
        return ConfigView(
            **asdict(self.value),
            doc2x_configured=doc2x,
            deepseek_configured=deepseek,
            ready=doc2x and deepseek,
        )

