"""Tests for sql/rounds.sql: the round played on the server (need internet and SUPABASE_DB_URL in .env).

The test world is small on purpose: Saka is the only Easy player of the Premier League and Mbappé the player of the day,
so the hidden player is known. Everything happens in a temporary schema, rolled back at the end (tests/conftest.py).
"""

import re
from datetime import date

import pytest
from psycopg import errors

from scripts.apply_schema import PROJECT_DIR
from scripts.load_squads import write
from tests.accounts import ANDREI, BOGDAN, CODE, as_owner, as_player, needs_database, refused

pytestmark = needs_database

ENGINE = (PROJECT_DIR / "games" / "guess-the-footballer" / "engine.js").read_text(encoding="utf-8")
GAME_HINTS = {key: int(after) for key, after in re.findall(r"\{ key: '(\w+)', after: (\d+) \}", ENGINE)}

SEASON = "2026-27"
SAKA, ODEGAARD, RICE, PALMER, MBAPPE, BELLINGHAM, ENDRICK = 7, 8, 41, 10, 9, 5, 16
ARSENAL, CHELSEA, REAL = 57, 61, 86

CLUBS = [
    {"id": ARSENAL, "name": "Arsenal FC", "short_name": "Arsenal", "tla": "ARS"},
    {"id": CHELSEA, "name": "Chelsea FC", "short_name": "Chelsea", "tla": "CHE"},
    {"id": REAL, "name": "Real Madrid CF", "short_name": "Real Madrid", "tla": "RMA"},
]
# Born far apart, so who is older does not depend on the day the tests run.
PLAYERS = [
    {"id": SAKA, "name": "Bukayo Saka", "date_of_birth": "2001-09-05", "nationality": "England", "country": "GB-ENG"},
    {"id": ODEGAARD, "name": "Martin Ødegaard", "date_of_birth": "1998-12-17", "nationality": "Norway", "country": "NO"},
    {"id": RICE, "name": "Declan Rice", "date_of_birth": "1999-01-14", "nationality": "England", "country": "GB-ENG"},
    {"id": PALMER, "name": "Cole Palmer", "date_of_birth": "2004-01-01", "nationality": "England", "country": "GB-ENG"},
    {"id": MBAPPE, "name": "Kylian Mbappé", "date_of_birth": "1998-12-20", "nationality": "France", "country": "FR"},
    {"id": BELLINGHAM, "name": "Jude Bellingham", "date_of_birth": "2003-06-29", "nationality": "England",
     "country": "GB-ENG"},
    {"id": ENDRICK, "name": "Endrick", "date_of_birth": "2006-07-21", "nationality": "Brazil", "country": "BR"},
]


def entry(player, club, league, position, number, level):
    name = next(p["name"] for p in PLAYERS if p["id"] == player)
    return {"player_id": player, "club_id": club, "league_id": league, "position": position, "spot": None,
            "shirt_number": number, "tier": 2, "level": level, "display_name": name}


ENTRIES = [
    entry(SAKA, ARSENAL, "PL", "Forward", 7, "easy"),
    entry(ODEGAARD, ARSENAL, "PL", "Midfielder", 8, "medium"),
    entry(RICE, ARSENAL, "PL", "Midfielder", 41, "hard"),
    entry(PALMER, CHELSEA, "PL", "Midfielder", 10, "hard"),
    entry(MBAPPE, REAL, "PD", "Forward", 10, "easy"),
    entry(BELLINGHAM, REAL, "PD", "Midfielder", 5, "medium"),
    entry(ENDRICK, REAL, "PD", "Forward", None, None),  # no known number: never hidden
]
CLUES = [{"player_id": p["id"], "clues": [[{"type": "first", "of": p["id"]}], [{"type": "second", "of": p["id"]}]]}
         for p in PLAYERS if p["id"] != ENDRICK]
WRONG = [ODEGAARD, RICE, PALMER, MBAPPE, BELLINGHAM, ENDRICK]  # six players who are not Saka


@pytest.fixture
def world(db):
    write(db, SEASON, CLUBS, PLAYERS, ENTRIES, date(2026, 8, 1), clues=CLUES)
    db.execute("insert into daily_players (day, season_id, league_id, player_id) values (daily_date(), %s, 'PD', %s)",
               [SEASON, MBAPPE])
    return db


def call(db, function, *args):
    placeholders = ", ".join(["%s"] * len(args))
    return db.execute(f"select {function}({placeholders})", list(args)).fetchone()[0]


def start(db, league="PL", difficulty="easy"):
    return call(db, "start_round", league, SEASON, difficulty)


def guess(db, round_id, player):
    return call(db, "guess_player", round_id, player)


def hint(db, round_id, name):
    return call(db, "open_hint", round_id, name)


def secret(db, round_id):
    """What only the database knows, read as its owner."""
    as_owner(db)
    return db.execute("select player_id, club_id from round_secrets where round_id = %s", [round_id]).fetchone()


def run_out_of_time(db, round_id):
    """Moves the round two minutes into the past, as its owner: a test cannot wait for the clock."""
    as_owner(db)
    db.execute("update game_results set started_at = started_at - interval '2 minutes' where id = %s", [round_id])
    db.execute("update round_secrets set ends_at = ends_at - interval '2 minutes' where round_id = %s", [round_id])


def age_of(db, born):
    return db.execute("select extract(year from age(daily_date(), %s::date))::integer", [born]).fetchone()[0]


# Starting.


@pytest.mark.parametrize("user", [None, BOGDAN], ids=["visitor", "player"])
def test_a_round_hides_a_player_of_its_league_and_level(world, user):
    as_player(world, user)
    view = start(world)
    assert (view["finished"], view["player_id"], view["attempts"], view["hints"]) == (False, None, [], {})
    assert view["clue"] == [{"type": "first", "of": SAKA}]  # the first clue is the hidden player's, nothing more
    assert (view["clue_count"], view["clues"]) == (2, None)  # that a second one exists, not what it says
    assert secret(world, view["round_id"]) == (SAKA, ARSENAL)


def test_the_round_lasts_90_seconds_on_the_database_clock(world):
    as_player(world, BOGDAN)
    view = start(world)
    assert view["seconds_left"] == 90
    as_owner(world)
    query = ("select s.ends_at - r.started_at from round_secrets s join game_results r on r.id = s.round_id"
             " where r.id = %s")
    assert str(world.execute(query, [view["round_id"]]).fetchone()[0]) == "0:01:30"


def test_a_level_without_players_cannot_start(world):
    as_player(world, BOGDAN)
    refused(world, errors.RaiseException, lambda: start(world, difficulty="hard", league="PD"))


@pytest.mark.parametrize("user", [None, BOGDAN], ids=["visitor", "player"])
def test_the_browser_cannot_read_who_is_hidden(world, user):
    as_player(world, user)
    start(world)
    for query in ("select player_id from round_secrets", "select clues from player_clues"):
        refused(world, errors.InsufficientPrivilege, lambda q=query: world.execute(q))


def test_the_players_own_row_says_nothing_until_the_end(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    row = world.execute("select target_player_id, verified from game_results where id = %s", [round_id]).fetchone()
    assert row == (None, True)


# Guessing.


@pytest.mark.parametrize(
    "player, tiles",
    [
        (ODEGAARD, {"team": "match", "position": "miss", "age": "down", "number": "down", "nationality": "miss"}),
        (PALMER, {"team": "miss", "position": "miss", "age": "up", "number": "down", "nationality": "match"}),
        (ENDRICK, {"team": "miss", "position": "match", "age": "up", "number": None, "nationality": "miss"}),
    ],
    ids=["same-club-older", "younger-same-country", "unknown-number"],
)
def test_a_guess_gets_only_the_tiles(world, player, tiles):
    as_player(world, BOGDAN)
    view = guess(world, start(world)["round_id"], player)
    assert view["attempts"] == [{"player_id": player, **tiles}]
    assert (view["finished"], view["player_id"], view["points"]) == (False, None, None)


def test_the_right_guess_wins_and_shows_the_player_and_the_points(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    guess(world, round_id, PALMER)
    view = guess(world, round_id, SAKA)
    assert (view["finished"], view["won"], view["player_id"], view["points"]) == (True, True, SAKA, 50)
    assert view["clues"] == [[{"type": "first", "of": SAKA}], [{"type": "second", "of": SAKA}]]  # for the result page
    row = world.execute("select guesses, hints_used, won, target_player_id from game_results where id = %s",
                        [round_id]).fetchone()
    assert row == (2, 0, True, SAKA)


def test_six_wrong_guesses_lose_the_round(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    for player in WRONG:
        view = guess(world, round_id, player)
    assert (view["finished"], view["won"], view["player_id"], view["points"]) == (True, False, SAKA, 0)


def test_a_guess_after_the_end_does_not_count(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    guess(world, round_id, SAKA)
    view = guess(world, round_id, PALMER)
    assert (len(view["attempts"]), view["won"]) == (1, True)


@pytest.mark.parametrize("player", [PALMER, 999], ids=["twice", "unknown"])
def test_a_repeated_or_unknown_player_is_refused(world, player):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    guess(world, round_id, PALMER)
    refused(world, errors.RaiseException, lambda: guess(world, round_id, player))


# The clock.


def test_when_the_time_is_over_the_round_is_lost_and_the_guess_does_not_count(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    guess(world, round_id, PALMER)
    run_out_of_time(world, round_id)
    as_player(world, BOGDAN)
    view = guess(world, round_id, SAKA)
    assert (view["finished"], view["won"], view["timed_out"], view["points"]) == (True, False, True, 0)
    assert (len(view["attempts"]), view["player_id"], view["seconds_left"]) == (1, SAKA, 0)


def test_a_round_left_without_a_guess_is_lost_on_the_next_look(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    run_out_of_time(world, round_id)
    as_player(world, BOGDAN)
    view = call(world, "get_round", round_id)
    assert (view["finished"], view["timed_out"], view["attempts"]) == (True, True, [])
    as_owner(world)
    row = world.execute("select guesses, finished_at = started_at + interval '90 seconds' from game_results"
                        " where id = %s", [round_id]).fetchone()
    assert row == (0, True)  # closed when the time ran out, not when somebody looked


# Hints.


def test_the_hints_open_when_the_game_says(world):
    assert len(GAME_HINTS) == 3  # the second clue, the team, the age
    assert {name: world.execute("select hint_after(%s)", [name]).fetchone()[0] for name in GAME_HINTS} == GAME_HINTS


@pytest.mark.parametrize("name", ["more", "team", "age"])
def test_a_hint_cannot_open_before_its_guesses(world, name):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    for player in WRONG[: GAME_HINTS[name] - 1]:
        guess(world, round_id, player)
    refused(world, errors.RaiseException, lambda: hint(world, round_id, name))


def test_each_hint_gives_its_value_and_costs_half_a_step(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    for player in WRONG[:4]:
        guess(world, round_id, player)
    hint(world, round_id, "more")
    hint(world, round_id, "team")
    view = hint(world, round_id, "age")
    hint(world, round_id, "age")  # a second time costs nothing more
    assert view["hints"] == {
        "more": [{"type": "second", "of": SAKA}],
        "team": {"club_id": ARSENAL, "club": "Arsenal"},
        "age": age_of(world, "2001-09-05"),
    }
    view = guess(world, round_id, SAKA)
    assert view["points"] == 10  # Easy, won at the 5th guess with 3 hints: at least one step


def test_an_unknown_hint_is_refused(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    guess(world, round_id, PALMER)
    refused(world, errors.RaiseException, lambda: hint(world, round_id, "name"))


# Whose round.


@pytest.mark.parametrize("other", [ANDREI, None], ids=["another-player", "visitor"])
@pytest.mark.parametrize("action", ["guess", "hint", "look"])
def test_nobody_else_can_play_or_see_a_round(world, other, action):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    guess(world, round_id, PALMER)
    as_player(world, other)
    do = {"guess": lambda: guess(world, round_id, RICE), "hint": lambda: hint(world, round_id, "more"),
          "look": lambda: call(world, "get_round", round_id)}[action]
    refused(world, errors.RaiseException, do)


def test_a_logged_in_player_cannot_take_over_a_visitors_round(world):
    as_player(world, None)
    round_id = start(world)["round_id"]
    as_player(world, BOGDAN)
    refused(world, errors.RaiseException, lambda: guess(world, round_id, SAKA))


def test_a_visitor_plays_a_whole_round_without_an_account(world):
    as_player(world, None)
    round_id = start(world)["round_id"]
    view = guess(world, round_id, SAKA)
    assert (view["won"], view["player_id"]) == (True, SAKA)
    as_owner(world)
    assert world.execute("select user_id from game_results where id = %s", [round_id]).fetchone() == (None,)


def test_a_visitors_rounds_are_deleted_a_day_later(world):
    as_player(world, None)
    old = start(world)["round_id"]
    as_owner(world)
    world.execute("update game_results set started_at = started_at - interval '2 days' where id = %s", [old])
    as_player(world, None)
    start(world)
    as_owner(world)
    assert world.execute("select count(*) from game_results where id = %s", [old]).fetchone() == (0,)


def test_the_browser_cannot_finish_a_server_round_itself(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    refused(world, errors.InsufficientPrivilege, lambda: world.execute(
        "update game_results set won = true, guesses = 1, finished_at = now() where id = %s", [round_id]))


@pytest.mark.parametrize("helper", ["round_view(uuid)", "close_if_late(uuid)", "hide_player(uuid, integer, text)"])
@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_the_browser_cannot_call_the_helpers(world, role, helper):
    query = "select has_function_privilege(%s, %s, 'execute')"
    assert world.execute(query, [role, helper]).fetchone() == (False,)


# The round of the day.


def test_the_round_of_the_day_hides_the_calendars_player(world):
    as_player(world, BOGDAN)
    view = call(world, "start_day_round")
    assert (view["league_id"], view["difficulty"], view["clue"]) == ("PD", "easy", [{"type": "first", "of": MBAPPE}])
    assert secret(world, view["round_id"]) == (MBAPPE, REAL)


def test_a_player_gets_back_his_round_of_the_day(world):
    as_player(world, BOGDAN)
    first = call(world, "start_day_round")["round_id"]
    guess(world, first, PALMER)
    view = call(world, "start_day_round")
    assert (view["round_id"], len(view["attempts"])) == (first, 1)


def test_the_player_of_the_day_can_still_be_guessed_after_he_left_the_five_leagues(world):
    world.execute("update squad_entries set valid_to = daily_date() where player_id = %s", [MBAPPE])
    as_player(world, BOGDAN)
    round_id = call(world, "start_day_round")["round_id"]
    view = guess(world, round_id, MBAPPE)
    assert (view["won"], view["player_id"]) == (True, MBAPPE)


def test_a_visitor_can_play_the_round_of_the_day_but_it_counts_for_nothing(world):
    as_player(world, None)
    first = call(world, "start_day_round")["round_id"]
    assert call(world, "start_day_round")["round_id"] != first


# The code of the result page.


def test_the_code_is_saved_once_after_the_end(world):
    as_player(world, BOGDAN)
    round_id = start(world)["round_id"]
    refused(world, errors.RaiseException, lambda: call(world, "save_round_code", round_id, CODE))  # still running
    guess(world, round_id, SAKA)
    call(world, "save_round_code", round_id, CODE)
    refused(world, errors.RaiseException, lambda: call(world, "save_round_code", round_id, CODE))
    assert world.execute("select round_code from game_results where id = %s", [round_id]).fetchone() == (CODE,)


def test_a_visitor_has_no_code_to_save(world):
    as_player(world, None)
    round_id = start(world)["round_id"]
    guess(world, round_id, SAKA)
    refused(world, errors.InsufficientPrivilege, lambda: call(world, "save_round_code", round_id, CODE))


def test_the_clues_are_loaded_as_json(world):
    as_owner(world)
    row = world.execute("select clues from player_clues where player_id = %s", [SAKA]).fetchone()
    assert row == ([[{"type": "first", "of": SAKA}], [{"type": "second", "of": SAKA}]],)
