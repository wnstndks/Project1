"""`tests/clocks.pin_service_clocks` must cover every clocked service the app builds.

A fixed-date API test (`TODAY`) leaked to the wall clock four times (ISSUE-051/054/062 and a
pretrade test through an unpinned rule service). This test fails as soon as `app/deps.py` gets
a builder whose service takes a `today` clock that the helper does not pin.
"""

import inspect
import typing

from app import deps

from .clocks import PINNED


def _clocked_builders() -> set[str]:
    out = set()
    for name, fn in vars(deps).items():
        if not name.startswith("get_") or not inspect.isfunction(fn):
            continue
        try:
            ret = typing.get_type_hints(fn).get("return")
        except Exception:  # noqa: BLE001 - an unresolvable hint is not a service builder
            continue
        if inspect.isclass(ret) and "today" in inspect.signature(ret.__init__).parameters:
            out.add(name)
    return out


def test_every_clocked_service_builder_is_pinned_by_the_test_helper():
    clocked = _clocked_builders()
    assert clocked, "found no clocked builder: the check itself is broken"
    assert clocked <= set(PINNED), f"pin these in tests/clocks.py: {sorted(clocked - set(PINNED))}"


def test_the_helper_pins_only_builders_that_exist():
    assert set(PINNED) <= {n for n in vars(deps) if n.startswith("get_")}
