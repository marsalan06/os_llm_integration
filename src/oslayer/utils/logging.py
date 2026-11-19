"""Logging setup that deliberately excludes user-provided content."""

from __future__ import annotations

import logging
from pathlib import Path

_FORBIDDEN_METADATA_KEYS = {"content", "input", "prompt", "response", "source_text", "text"}


def configure_logging(level: str = "INFO", log_file: Path | None = None) -> None:
    """Configure metadata-only application logging once per process."""

    numeric_level = getattr(logging, level.upper(), None)
    if not isinstance(numeric_level, int):
        raise ValueError(f"Unsupported log level: {level}")

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
        force=True,
    )


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    **metadata: object,
) -> None:
    """Log a named event after rejecting keys likely to contain private text."""

    unsafe = _FORBIDDEN_METADATA_KEYS.intersection(key.lower() for key in metadata)
    if unsafe:
        raise ValueError(f"Private content metadata is not allowed in logs: {sorted(unsafe)}")
    suffix = " ".join(f"{key}={value!r}" for key, value in sorted(metadata.items()))
    logger.log(level, "%s%s", event, f" {suffix}" if suffix else "")
