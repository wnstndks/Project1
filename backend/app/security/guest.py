"""A room lent to a guest (DECISIONS.md D-038, AM_GUEST_ROOM).

A room is writable: the guest's ledger, rules, policy, learning progress and imports all
work, which is the point of it. What stays off is a short, explicit list of owner-only jobs
that would spend the owner's PC on the guest's click. This is a deny list, not a second allow
list: a write route added later works in a room unless someone lists it here.
"""

import re

NOT_ALLOWED_DETAIL = "체험방에서는 쓸 수 없는 기능이에요"
NOT_ALLOWED_CODE = "guest_room_not_allowed"

# (method, full-path pattern). tests/test_auth.py checks every entry against a served route.
GUEST_ROOM_DENYLIST: tuple[tuple[str, re.Pattern[str]], ...] = (
    # Trains the forecaster in a background thread: downloads years of bars for about 65
    # symbols, then minutes of CPU, and writes model files to the room's volume. It starts
    # even without lightgbm (scikit-learn fallback).
    ("POST", re.compile(r"/api/forecasts/train")),
    # The old LSTM comparison model. Answers 501 without torch, which the image leaves out;
    # listed so that an image built with torch does not start training for a guest either.
    ("POST", re.compile(r"/api/predictions/[^/]+/train")),
)
# Not listed, on purpose: POST /api/gurus/sync and POST /api/congress/sync. Opening the
# compare page or a stock page starts the very same background sync through a GET, and both
# only fetch what is due (TTL, one run at a time), so refusing the buttons would not spare
# the public sources a single request.


def denied_in_guest_room(method: str, path: str) -> bool:
    return any(m == method and pattern.fullmatch(path) for m, pattern in GUEST_ROOM_DENYLIST)
