from oslayer.core.contracts import AppState, ErrorCode, TextResult


def test_text_result_is_success_only_for_clean_result() -> None:
    success = TextResult(state=AppState.RESULT, message="Ready", response_text="Answer")
    failure = TextResult(
        state=AppState.ERROR,
        message="Failed",
        error_code=ErrorCode.UNEXPECTED,
    )

    assert success.is_success is True
    assert failure.is_success is False
