"""Shared by the database tests: acting like the browser of a player, and rounds written for a player.

A player is simulated the way Supabase does it: the `authenticated` role plus the user ID in the request claims,
which is what auth.uid() reads.
"""

import json
import os
from uuid import uuid4

import pytest
from dotenv import load_dotenv

from scripts.apply_schema import PROJECT_DIR

load_dotenv(PROJECT_DIR / ".env")
URL = os.environ.get("SUPABASE_DB_URL")
needs_database = pytest.mark.skipif(not URL, reason="lipsește SUPABASE_DB_URL în .env")

BOGDAN, ANDREI = uuid4(), uuid4()
CODE = "WzEsInByZW1pZXItbGVhZ3VlIl0"  # the database stores the code, it never reads it


def as_player(db, user):
    """From here on the connection acts like the browser of `user`; None is a visitor who is not logged in."""
    claims = json.dumps({"sub": str(user), "role": "authenticated"}) if user else ""
    db.execute("set local role authenticated" if user else "set local role anon")
    db.execute("select set_config('request.jwt.claims', %s, true)", [claims])


def as_owner(db):
    db.execute("reset role")


def _acting(db):
    """(role, claims) of whoever the connection acts as now, so a helper can step out as the owner and come back."""
    return db.execute("select current_user, current_setting('request.jwt.claims', true)").fetchone()


def _back(db, acting):
    role, claims = acting
    db.execute("reset role" if role not in ("anon", "authenticated") else f"set local role {role}")
    db.execute("select set_config('request.jwt.claims', %s, true)", [claims or ""])


# The browser has no door of its own to write a round since 29 Nov 2026 (rounds.sql is the only one). These two write
# a round as the server's functions would, for the player the connection acts as, so the profile, the album and the
# points can be tested without playing a whole round each time. On an error the test's savepoint is rolled back, and
# with it the role, so they need no cleanup of their own.
def start(db, league="PL", season="2026-27", difficulty="medium"):
    acting = _acting(db)
    user = db.execute("select auth.uid()").fetchone()[0]
    as_owner(db)
    round_id = db.execute(
        "insert into game_results (user_id, league_id, season_id, difficulty, verified) values (%s, %s, %s, %s, true)"
        " returning id",
        [user, league, season, difficulty],
    ).fetchone()[0]
    _back(db, acting)
    return round_id


def finish(db, round_id, guesses=3, hints=0, won=True, target=7, code=CODE):
    acting = _acting(db)
    as_owner(db)
    points = db.execute(
        "update game_results set finished_at = now(), guesses = %s, hints_used = %s, won = %s,"
        " target_player_id = %s, round_code = %s where id = %s and finished_at is null returning points",
        [guesses, hints, won, target, code, round_id],
    ).fetchone()[0]
    _back(db, acting)
    return points


def refused(db, error, action):
    """The action must be refused by the database with the given error."""
    with pytest.raises(error), db.transaction():
        action()
