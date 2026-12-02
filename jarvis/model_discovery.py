"""Automatic Gemini model discovery and ranking when configured models are retired."""

from __future__ import annotations

import re
from typing import Any, Iterable

_VERSION_RE = re.compile(r"^gemini-(\d+)(?:\.(\d+))?(?:-|$)")

_QUOTA_SIGNALS = ("429", "quota", "exhausted", "resource_exhausted", "rate limit", "1011")
_UNAVAILABLE_SIGNALS = (
    "404",
    "not_found",
    "not found",
    "no longer available",
    "deprecated",
    "not supported for",
    "unsupported model",
    "invalid model",
    "1008",
)

_CODING_DISALLOWED = (
    "image",
    "tts",
    "embedding",
    "transcribe",
    "translate",
    "robotics",
    "nano-banana",
    "omni",
    "live",
    "audio",
    "veo",
    "imagen",
    "aqa",
)

_LIVE_DISALLOWED = ("translate", "transcribe", "robotics", "image")


def is_model_unavailable_error(exc: BaseException) -> bool:
    """Return True when an exception indicates a retired/missing model (not transient quota)."""
    low = str(exc).lower()
    if any(sig in low for sig in _QUOTA_SIGNALS):
        return False
    return any(sig in low for sig in _UNAVAILABLE_SIGNALS)


def _parse_gemini_version(name: str) -> tuple[int, int]:
    match = _VERSION_RE.match(name.lower())
    if not match:
        return (0, 0)
    return (int(match.group(1)), int(match.group(2) or 0))


def _strip_models_prefix(raw_name: str) -> str:
    cleaned = raw_name.strip()
    return cleaned[7:] if cleaned.startswith("models/") else cleaned


def rank_coding_models(
    model_names: Iterable[str],
    *,
    prefer_fast: bool = False,
    exclude: Iterable[str] = (),
) -> list[str]:
    """Filter and sort coding-capable Gemini models from newest/best to oldest."""
    excluded = {_strip_models_prefix(x).lower() for x in exclude}
    candidates: list[str] = []
    seen: set[str] = set()
    for raw in model_names:
        name = _strip_models_prefix(raw)
        low = name.lower()
        if not low.startswith("gemini-") or low in excluded or low in seen:
            continue
        if any(tok in low for tok in _CODING_DISALLOWED):
            continue
        seen.add(low)
        candidates.append(name)

    def _sort_key(name: str) -> tuple[Any, ...]:
        low = name.lower()
        major, minor = _parse_gemini_version(low)
        not_lite = 0 if "lite" in low else 1
        not_preview = 0 if "preview" in low else 1
        if prefer_fast:
            return (1 if "flash" in low else 0, major, minor, not_lite, not_preview, low)
        tier = 1 if ("pro" in low or "hydrogen" in low) else (0 if "flash" in low else 1)
        return (major, minor, tier, not_lite, not_preview, low)

    candidates.sort(key=_sort_key, reverse=True)
    return candidates


def rank_live_models(
    model_names: Iterable[str],
    *,
    exclude: Iterable[str] = (),
) -> list[str]:
    """Filter and sort Gemini Live bidi models from newest/most capable to oldest."""
    excluded = {_strip_models_prefix(x).lower() for x in exclude}
    candidates: list[str] = []
    seen: set[str] = set()
    for raw in model_names:
        name = _strip_models_prefix(raw)
        low = name.lower()
        if not low.startswith("gemini-") or low in excluded or low in seen:
            continue
        if "live" not in low and "native-audio" not in low:
            continue
        if any(tok in low for tok in _LIVE_DISALLOWED):
            continue
        seen.add(low)
        candidates.append(name)

    def _sort_key(name: str) -> tuple[Any, ...]:
        low = name.lower()
        major, minor = _parse_gemini_version(low)
        ext = 1 if "extended-thinking" in low else 0
        not_preview = 0 if "preview" in low else 1
        return (major, minor, ext, not_preview, low)

    candidates.sort(key=_sort_key, reverse=True)
    return candidates


def _list_action_models(client: Any, required_action: str) -> list[str]:
    """Query `client.models.list()` for models supporting `required_action`."""
    try:
        models = client.models.list()
    except Exception:
        return []
    matched: list[str] = []
    for item in models:
        actions = getattr(item, "supported_actions", None) or []
        if required_action in actions:
            raw_name = getattr(item, "name", "") or ""
            if raw_name:
                matched.append(_strip_models_prefix(raw_name))
    return matched


def discover_coding_models(
    client: Any,
    *,
    prefer_fast: bool = False,
    exclude: Iterable[str] = (),
) -> list[str]:
    """Discover and rank available `generateContent` Gemini coding models."""
    return rank_coding_models(
        _list_action_models(client, "generateContent"),
        prefer_fast=prefer_fast,
        exclude=exclude,
    )


def discover_live_models(
    client: Any,
    *,
    exclude: Iterable[str] = (),
) -> list[str]:
    """Discover and rank available `bidiGenerateContent` Gemini Live models."""
    return rank_live_models(
        _list_action_models(client, "bidiGenerateContent"),
        exclude=exclude,
    )
