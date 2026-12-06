import pytest

from oslayer.platform.windows.clipboard import ClipboardError, read_clipboard


def test_unicode_multiline_and_one_read():
    copies = iter(["سلام\nUnicode", "second"])
    assert read_clipboard(lambda: next(copies)) == "سلام\nUnicode"
    assert next(copies) == "second"


@pytest.mark.parametrize("value", ["", "  \n", b"not text", None, "a\x00b"])
def test_rejects_empty_and_non_text(value):
    with pytest.raises(ClipboardError, match="plain text"):
        read_clipboard(lambda: value)


def test_reports_unavailable_clipboard():
    def paste():
        raise OSError("native error")

    with pytest.raises(ClipboardError, match="Copy the text again"):
        read_clipboard(paste)
