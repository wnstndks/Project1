"""The date-independence check checks itself (tests/shifted_clock.py).

A guard that silently does nothing is worse than none: if the clock stopped moving, every
shifted run would report "ok" and prove nothing. So in every run, shifted or not, the first
test compares the process clock with the real one and expects exactly the shift the
environment asked for. The rest cover the runner: it passes a passing run through and turns
a failing one into a non-zero exit with the test named.
"""

import os
import time
from datetime import date, datetime

import pytest
import time_machine

from tests import shifted_clock

DAYS = int(os.environ.get(shifted_clock.ENV) or 0)


@pytest.fixture(autouse=True)
def _logs_under_tmp_path(tmp_path, monkeypatch):
    """The runner keeps the logs of a failed run; here they go where pytest cleans up."""
    monkeypatch.setattr(shifted_clock.tempfile, "tempdir", str(tmp_path))


def test_the_clock_is_exactly_as_far_ahead_as_the_environment_says():
    hatch = time_machine.escape_hatch
    assert hatch.is_travelling() == (DAYS != 0)
    # The machine's own clock, whatever this process pretends.
    real = hatch.time.time() if hatch.is_travelling() else time.time()
    assert time.time() - real == pytest.approx(DAYS * 86400, abs=5)
    pretended = date.fromtimestamp(real + DAYS * 86400)
    # Every way the app reads the date agrees, including a clock bound before the move
    # (how services hold `today=date.today`) and one hidden in a lambda (ISSUE-062).
    in_a_lambda = lambda: datetime.now().date()  # noqa: E731
    assert date.today() == pretended
    assert datetime.now().date() == pretended
    assert shifted_clock.clock_bound_before_travel() == pretended
    assert in_a_lambda() == pretended
    assert shifted_clock.header() == (
        None if DAYS == 0 else f"clock: {DAYS:+d} days (AM_TEST_DAYS_AHEAD), today is {pretended}"
    )


def test_a_passing_run_passes(capsys):
    assert shifted_clock.main([str(DAYS), "--", "tests/test_health.py"]) == 0
    out = capsys.readouterr().out
    assert f"ok   {DAYS:+5d} days ({date.today().isoformat()}): " in out
    assert " passed in " in out  # pytest's own result line made it into the summary
    assert "date-independent: yes" in out


def test_a_failing_run_fails_and_names_the_test(tmp_path, capsys):
    """A test that only passes on the day it was written, run one day later."""
    written = date.today().isoformat()
    probe = tmp_path / "test_written_today.py"
    probe.write_text(
        "import os, time\n"
        "from datetime import date\n"
        "import time_machine\n"
        f"days = int(os.environ['{shifted_clock.ENV}'])\n"
        "if days:  # outside tests/, so conftest.py is not there to move the clock\n"
        "    time_machine.travel(time.time() + days * 86400, tick=True).start()\n"
        "def test_only_passes_on_the_day_it_was_written():\n"
        f"    assert date.today().isoformat() == '{written}'\n",
        encoding="utf-8",
    )
    assert shifted_clock.main([str(DAYS), "--", str(probe)]) == 0  # the day it was written
    capsys.readouterr()
    assert shifted_clock.main([str(DAYS + 1), "--", str(probe)]) == 1  # the day after
    out = capsys.readouterr().out
    assert f"FAIL {DAYS + 1:+5d} days" in out
    assert "test_only_passes_on_the_day_it_was_written" in out
    # The traceback is printed too (the line of source only appears there), so a CI log is
    # enough to see what failed and why.
    assert f"----- {DAYS + 1:+d} days: what pytest said" in out
    assert "assert date.today().isoformat() ==" in out
    assert "date-independent: NO" in out


def test_summary_reads_the_result_line_and_the_failures(tmp_path):
    log = tmp_path / "plus45.log"
    log.write_text(
        "# AM_TEST_DAYS_AHEAD=45: run as 2027-01-01\n"
        "....F..\n"
        "FAILED tests/test_news.py::test_news_endpoint - IndexError: list index out of range\n"
        "ERROR tests/test_x.py::test_y - RuntimeError\n"
        "========= 1 failed, 5 passed, 1 error in 1.20s =========\n",
        encoding="utf-8",
    )
    result, failures = shifted_clock._summary(log)
    assert result == "1 failed, 5 passed, 1 error in 1.20s"
    assert failures == [
        "FAILED tests/test_news.py::test_news_endpoint - IndexError: list index out of range",
        "ERROR tests/test_x.py::test_y - RuntimeError",
    ]
    # The details start at pytest's first section line; the progress dots are left out.
    log.write_text(
        "# AM_TEST_DAYS_AHEAD=45: run as 2027-01-01\n"
        "....F..\n"
        "=========== FAILURES ===========\n"
        "E   IndexError: list index out of range\n"
        "1 failed, 6 passed in 1.20s\n",
        encoding="utf-8",
    )
    assert shifted_clock._details(log).splitlines() == [
        "=========== FAILURES ===========",
        "E   IndexError: list index out of range",
        "1 failed, 6 passed in 1.20s",
    ]
    empty = tmp_path / "empty.log"
    empty.write_text("", encoding="utf-8")
    assert shifted_clock._summary(empty) == ("no result line (see the log)", [])
    # A run that crashed before any section line: everything it printed.
    crashed = tmp_path / "crashed.log"
    crashed.write_text("# header\nImportError: no module\n", encoding="utf-8")
    assert shifted_clock._details(crashed) == "# header\nImportError: no module"
