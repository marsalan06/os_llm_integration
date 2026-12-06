import pytest

from oslayer.platform.base import DesktopPlatformError
from oslayer.platform.windows.single_instance import desktop_mutex


class Mutex:
    def __init__(self, result=20, error=0):
        self.result = result
        self.error = error
        self.closed = []

    def CreateMutexW(self, security, owner, name):
        assert name.startswith("Local\\")
        return self.result

    def get_last_error(self):
        return self.error

    def CloseHandle(self, handle):
        self.closed.append(handle)


def test_closes_mutex_after_startup_failure():
    mutex = Mutex()
    with pytest.raises(ValueError), desktop_mutex(mutex):
        raise ValueError("startup failed")
    assert mutex.closed == [20]


def test_duplicate_does_not_enter_body():
    mutex = Mutex(error=183)
    with pytest.raises(DesktopPlatformError, match="already open"), desktop_mutex(mutex):
        pytest.fail("Duplicate instance started")
    assert mutex.closed == [20]


def test_failed_acquire_does_not_close_invalid_handle():
    mutex = Mutex(result=0, error=5)
    with pytest.raises(DesktopPlatformError, match="could not reserve"), desktop_mutex(mutex):
        pytest.fail("Startup ran without mutex")
    assert mutex.closed == []
