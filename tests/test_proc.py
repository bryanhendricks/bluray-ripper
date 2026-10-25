import sys
import time

import pytest

from bdrip import proc
from bdrip.errors import ToolFailedError, ToolNotFoundError, ToolTimeoutError

PY = sys.executable


def test_run_captures_output():
    res = proc.run([PY, "-c", "import sys; print('out'); print('err', file=sys.stderr)"])
    assert res.returncode == 0 and res.stdout.strip() == "out" and res.stderr.strip() == "err"


def test_run_check_raises_with_stderr_tail():
    with pytest.raises(ToolFailedError) as exc:
        proc.run([PY, "-c", "import sys; print('boom', file=sys.stderr); sys.exit(3)"])
    assert "status 3" in str(exc.value) and "boom" in str(exc.value)


def test_run_missing_tool():
    with pytest.raises(ToolNotFoundError):
        proc.run(["definitely-not-a-real-tool-bdrip"])


def test_run_timeout():
    with pytest.raises(ToolTimeoutError):
        proc.run([PY, "-c", "import time; time.sleep(10)"], timeout=0.5)


def test_stream_splits_on_carriage_returns():
    lines = []
    script = "import sys; sys.stdout.write('a 10%\\rb 20%\\rc\\nlast'); sys.stderr.write('warn\\n')"
    res = proc.stream([PY, "-c", script], lines.append)
    assert lines == ["a 10%", "b 20%", "c", "last"]
    assert res.returncode == 0 and res.stderr == "warn"


def test_stream_terminates_child_on_exception():
    script = "import time\nfor i in range(100):\n    print(i, flush=True)\n    time.sleep(0.05)"
    seen = []

    def on_line(line):
        seen.append(line)
        if len(seen) == 3:
            raise KeyboardInterrupt

    start = time.monotonic()
    with pytest.raises(KeyboardInterrupt):
        proc.stream([PY, "-c", script], on_line)
    assert time.monotonic() - start < 4


def test_stream_idle_timeout():
    res = proc.stream([PY, "-c", "import time; print('x', flush=True); time.sleep(30)"], lambda l: None,
                      idle_timeout=1)
    assert res.timed_out
