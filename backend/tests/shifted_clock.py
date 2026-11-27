"""Run the test suite as if it were a later day (ISSUE-051, ISSUE-054, ISSUE-062).

The fixtures live on fixed dates (`conftest.TODAY`, fake prices that end there) while the
services read the real clock unless a test pins it. A test that forgets to pin it passes on
the day it is written and fails weeks later, when a window counted back from "today" has
slid past the fixture data. This check finds those tests before the calendar does:

    py -3.11 -m uv run python -m tests.shifted_clock            (from backend/: +1, +45, +400 days)
    py -3.11 -m uv run python -m tests.shifted_clock 45 -- tests/test_news.py -x

Every shift is a full pytest run in its own process; they run side by side and the exit code
is 0 only when all of them pass. Arguments after `--` go to pytest as they are.

How it works: `time-machine` (dev dependency) moves the clock of the whole test process at
the C level, so `date.today()`, `datetime.now()` and `time.time()` all answer N days ahead,
including clocks that were captured earlier as a default argument or inside a lambda. That
last part is why this is not a list of services to patch: such a list missed a lambda once
(ISSUE-062). Nothing under app/ knows about any of this. `tests/conftest.py` calls
`start_from_env()` before it imports the app, so no module reads the real date first.

When a test fails here but passes in a plain run, pin its service's clock to the fixture
date with a dependency override (see `_news_as_of_now` in tests/test_news.py) or build its
data relative to today. Do not loosen the assertion.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ENV = "AM_TEST_DAYS_AHEAD"
# Tomorrow, past a month (most windows are 30 days), and past a year (the longest are 400).
DEFAULT_SHIFTS = (1, 45, 400)
BACKEND = Path(__file__).resolve().parent.parent

_traveller = None
_days = 0
# Bound while the clock is still the real one, the way a service binds `today=date.today` at
# import. tests/test_shifted_clock.py checks that it moves with everything else.
clock_bound_before_travel = date.today


def start_from_env() -> int:
    """Move this process's clock by AM_TEST_DAYS_AHEAD days (0 or unset: leave it alone)."""
    global _traveller, _days
    days = int(os.environ.get(ENV) or 0)
    if days == 0 or _traveller is not None:
        return _days
    try:
        import time_machine
    except ImportError as exc:  # the dev group is not installed
        raise RuntimeError(f"{ENV} needs the dev dependency time-machine: run `uv sync`") from exc
    # A float is a POSIX timestamp: no time zone to get wrong. tick=True lets time run on.
    _traveller = time_machine.travel(time.time() + days * 86400, tick=True)
    _traveller.start()
    _days = days
    return days


def header() -> str | None:
    """A line for pytest's header, so a log always says which day the run believed it was."""
    if _days == 0:
        return None
    return f"clock: {_days:+d} days ({ENV}), today is {date.today().isoformat()}"


def _summary(log: Path) -> tuple[str, list[str]]:
    """pytest's last result line and its FAILED/ERROR lines, from a captured log."""
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    result = next(
        (ln.strip("= ") for ln in reversed(lines) if re.search(r"\d+ (passed|failed|error)", ln)),
        "no result line (see the log)",
    )
    return result, [ln for ln in lines if ln.startswith(("FAILED ", "ERROR "))]


def _details(log: Path) -> str:
    """What pytest printed after its progress dots: the tracebacks and the summary. The
    whole log when it never got that far (a crash before the first test)."""
    lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith("=") and ln.endswith("=")), 0)
    return "\n".join(lines[start:])


def _say(text: str) -> None:
    """print, except that a character the console cannot show (cp949 on a Korean Windows)
    becomes a `?` instead of an exception: test output can contain anything."""
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, errors="replace").decode(encoding, errors="replace"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tests.shifted_clock",
        description="Run pytest with the clock moved forward, once per shift.",
        epilog="Arguments after -- are passed to pytest.",
    )
    parser.add_argument(
        "days",
        nargs="*",
        type=int,
        help=f"days ahead (default: {' '.join(map(str, DEFAULT_SHIFTS))})",
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=0, help="runs at the same time (default: all of them)"
    )
    argv = sys.argv[1:] if argv is None else argv
    extra: list[str] = []
    if "--" in argv:
        split = argv.index("--")
        argv, extra = argv[:split], argv[split + 1 :]
    args = parser.parse_args(argv)
    shifts = args.days or list(DEFAULT_SHIFTS)
    jobs = args.jobs if args.jobs > 0 else len(shifts)

    try:
        import time_machine  # noqa: F401
    except ImportError:
        print("time-machine is not installed: run `uv sync` (it is in the dev group).")
        return 2

    logs = Path(tempfile.mkdtemp(prefix="shifted-clock-"))
    # The real date, also when this process is itself running shifted (its own tests do that).
    today = date.today() - timedelta(days=_days)
    # No -q here: pyproject's addopts already has one, and a second hides the result line.
    command = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *extra]
    pending = list(shifts)
    running: dict[int, tuple[subprocess.Popen, Path]] = {}
    failed: list[tuple[int, Path]] = []
    _say(f"pytest {' '.join(command[3:])}: {len(shifts)} shifts, {jobs} at a time")
    while pending or running:
        while pending and len(running) < jobs:
            days = pending.pop(0)
            log = logs / f"plus{days}.log"
            with log.open("w", encoding="utf-8") as out:
                # pytest prints no header in quiet mode, so the log says the date itself.
                out.write(f"# {ENV}={days}: run as {today + timedelta(days=days)}\n")
                out.flush()
                process = subprocess.Popen(
                    command,
                    cwd=BACKEND,
                    env=os.environ | {ENV: str(days), "PYTHONIOENCODING": "utf-8"},
                    stdout=out,
                    stderr=subprocess.STDOUT,
                )
            running[days] = (process, log)
        for days, (process, log) in list(running.items()):
            if process.poll() is None:
                continue
            del running[days]
            result, failures = _summary(log)
            ok = process.returncode == 0
            if not ok:
                failed.append((days, log))
            day = (today + timedelta(days=days)).isoformat()
            _say(f"{'ok  ' if ok else 'FAIL'} {days:+5d} days ({day}): {result}")
            for line in failures:
                _say(f"       {line}")
        time.sleep(0.5)
    if failed:
        # The tracebacks, so that a CI log (or a terminal) needs nothing else to act on.
        for days, log in sorted(failed):
            _say(f"\n----- {days:+d} days: what pytest said ({log}) -----")
            _say(_details(log))
        _say(f"\ndate-independent: NO (logs kept in {logs})")
        return 1
    shutil.rmtree(logs, ignore_errors=True)
    _say("date-independent: yes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
