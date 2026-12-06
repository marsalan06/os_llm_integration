from oslayer.ui.response_panel import ResponseActions


def test_copy_uses_only_current_explicit_result_and_close_discards_it():
    writes = []
    actions = ResponseActions(writes.append)
    actions.answer = "old"
    actions.answer = "current"
    assert not writes
    assert actions.copy() == "Response copied."
    actions.close()
    assert actions.copy() == "There is no response to copy."
    assert writes == ["current"]


def test_clipboard_failure_leaves_result_available():
    def write(_answer):
        raise OSError

    actions = ResponseActions(write)
    actions.answer = "answer"
    assert "Could not copy" in actions.copy()
    assert actions.answer == "answer"
