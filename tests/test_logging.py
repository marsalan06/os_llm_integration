import logging

import pytest

from oslayer.utils.logging import configure_logging, log_event


def test_configure_logging_rejects_unknown_level() -> None:
    with pytest.raises(ValueError, match="Unsupported log level"):
        configure_logging("LOUD")


@pytest.mark.parametrize("key", ["text", "source_text", "prompt", "response", "content"])
def test_log_event_rejects_private_content_keys(key) -> None:
    with pytest.raises(ValueError, match="Private content"):
        log_event(logging.getLogger("test"), logging.INFO, "unsafe", **{key: "private"})


def test_log_event_allows_non_content_metrics(caplog) -> None:
    with caplog.at_level(logging.INFO):
        log_event(
            logging.getLogger("test"),
            logging.INFO,
            "request_completed",
            model="local-model",
            output_chars=42,
        )

    assert "request_completed" in caplog.text
    assert "output_chars=42" in caplog.text
