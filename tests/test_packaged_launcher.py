import runpy
import sys
from pathlib import Path

_LAUNCHER = Path(__file__).resolve().parents[1] / "packaging" / "launcher.py"


def test_packaged_launcher_dispatches_desktop():
    launch = runpy.run_path(str(_LAUNCHER))["launch"]
    calls = []
    errors = []

    def run(args):
        calls.append(args)
        return 0

    assert launch(run, errors.append) == 0
    assert calls == [["--desktop"]]
    assert not errors


def test_windowed_startup_error_is_visible():
    launch = runpy.run_path(str(_LAUNCHER))["launch"]
    errors = []

    def run(_args):
        print("Desktop error: OS-Layer AI is already open.", file=sys.stderr)
        return 1

    assert launch(run, errors.append) == 1
    assert errors == ["Desktop error: OS-Layer AI is already open."]
