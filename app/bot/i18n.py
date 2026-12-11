"""Lightweight JSON i18n helper."""

from functools import lru_cache
import json
from pathlib import Path
from typing import Any

LOCALES_DIR = Path(__file__).resolve().parent / "locales"
SUPPORTED_LANGS = ("uz", "ru", "en")


@lru_cache(maxsize=1)
def _load_locales() -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = {}
    for lang in SUPPORTED_LANGS:
        path = LOCALES_DIR / f"{lang}.json"
        data[lang] = json.loads(path.read_text(encoding="utf-8"))
    return data


def t(lang: str, key: str, **kwargs: Any) -> str:
    """Translate key for language with fallback to 'uz'."""
    locales = _load_locales()
    chosen = lang if lang in locales else "uz"
    template = locales[chosen].get(key) or locales["uz"].get(key) or key
    if kwargs:
        try:
            return template.format(**kwargs)
        except Exception:
            return template
    return template
