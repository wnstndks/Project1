from pydantic import BaseModel, Field

from app.security.passwords import MAX_PASSWORD_CHARS


class SessionOut(BaseModel):
    # A login is configured on this server: /api answers 401 without a session.
    auth_required: bool
    # This browser holds a valid session cookie (always false when no login is configured).
    authenticated: bool
    # Read-only public demo: writes answer 403 `demo_read_only`.
    demo_mode: bool
    # An instance lent to a guest for their own holdings (D-038): writable, always behind the
    # login, and not the owner's ledger. The screen says whose data this is.
    guest_room: bool


class LoginIn(BaseModel):
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_CHARS)
