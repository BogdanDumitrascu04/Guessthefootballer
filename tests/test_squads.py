"""Tests for sql/squads.sql and the database part of scripts/load_squads.py (need internet and SUPABASE_DB_URL in .env).

Everything happens in a temporary schema, rolled back at the end (tests/conftest.py).
"""

from datetime import date

import pytest
from psycopg import errors

from scripts.load_squads import write
from tests.accounts import BOGDAN, as_player, needs_database, refused

pytestmark = needs_database

SEASON = "2026-27"
AUG, SEP, OCT = date(2026, 8, 1), date(2026, 9, 1), date(2026, 10, 1)
SAKA, ODEGAARD, PALMER, MBAPPE, BELLINGHAM = 7, 8, 10, 9, 5
ARSENAL, CHELSEA, REAL = 57, 61, 86

CLUBS = [
    {"id": ARSENAL, "name": "Arsenal FC", "short_name": "Arsenal", "tla": "ARS"},
    {"id": CHELSEA, "name": "Chelsea FC", "short_name": "Chelsea", "tla": "CHE"},
    {"id": REAL, "name": "Real Madrid CF", "short_name": "Real Madrid", "tla": "RMA"},
]
PLAYERS = [
    {"id": SAKA, "name": "Bukayo Saka", "date_of_birth": "2001-09-05", "nationality": "England"},
    {"id": ODEGAARD, "name": "Martin Ødegaard", "date_of_birth": "1998-12-17", "nationality": "Norway"},
    {"id": PALMER, "name": "Cole Palmer", "date_of_birth": "2002-05-06", "nationality": "England"},
    {"id": MBAPPE, "name": "Kylian Mbappé", "date_of_birth": "1998-12-20", "nationality": "France"},
    {"id": BELLINGHAM, "name": "Jude Bellingham", "date_of_birth": "2003-06-29", "nationality": "England"},
]


def entry(player, club, number, league="PL", level="easy"):
    name = next(p["name"] for p in PLAYERS if p["id"] == player)
    return {"player_id": player, "club_id": club, "league_id": league, "position": "Forward", "spot": "centreForward",
            "shirt_number": number, "tier": 1, "level": level, "display_name": name}


# Two players at Arsenal, so Saka can leave without emptying the club (a club never empties: update_squads()).
FIRST = [entry(SAKA, ARSENAL, 7), entry(ODEGAARD, ARSENAL, 8), entry(PALMER, CHELSEA, 10),
         entry(MBAPPE, REAL, 10, "PD"), entry(BELLINGHAM, REAL, 5, "PD")]


def load(db, entries, day):
    return write(db, SEASON, CLUBS, PLAYERS, entries, day)


def but(changes):
    """The first load with some players changed: {player: new entry or None for gone}."""
    return [changes.get(e["player_id"], e) for e in FIRST if changes.get(e["player_id"], e) is not None]


def history(db, player):
    query = "select club_id, valid_from, valid_to from squad_entries where player_id = %s order by valid_from, club_id"
    return db.execute(query, [player]).fetchall()


def open_rows(db):
    return db.execute("select count(*) from squad_entries where valid_to is null").fetchone()[0]


@pytest.fixture
def squads(db):
    load(db, FIRST, AUG)
    return db


def test_the_first_load_opens_one_row_per_player(db):
    assert load(db, FIRST, AUG) == (5, 0, 0)
    assert history(db, SAKA) == [(ARSENAL, AUG, None)]


def test_the_same_load_again_changes_nothing(squads):
    assert load(squads, FIRST, SEP) == (0, 0, 0)
    assert history(squads, SAKA) == [(ARSENAL, AUG, None)]


def test_a_transfer_closes_the_old_club_and_opens_the_new_one(squads):
    assert load(squads, but({SAKA: entry(SAKA, CHELSEA, 7)}), SEP) == (1, 0, 1)
    assert history(squads, SAKA) == [(ARSENAL, AUG, SEP), (CHELSEA, SEP, None)]


def test_a_move_to_another_league_is_a_transfer_too(squads):
    assert load(squads, but({SAKA: entry(SAKA, REAL, 11, "PD")}), SEP) == (1, 0, 1)
    assert history(squads, SAKA) == [(ARSENAL, AUG, SEP), (REAL, SEP, None)]


def test_a_player_who_left_the_five_leagues_is_closed(squads):
    assert load(squads, but({MBAPPE: None}), SEP) == (0, 0, 1)
    assert history(squads, MBAPPE) == [(REAL, AUG, SEP)]


def test_a_new_shirt_number_is_corrected_in_place(squads):
    assert load(squads, but({SAKA: entry(SAKA, ARSENAL, 11)}), SEP) == (0, 1, 0)
    assert history(squads, SAKA) == [(ARSENAL, AUG, None)]
    assert squads.execute("select shirt_number from squad_entries where player_id = %s", [SAKA]).fetchone() == (11,)


def test_a_player_back_at_his_old_club_opens_his_row_again(squads):
    load(squads, but({SAKA: entry(SAKA, CHELSEA, 7)}), SEP)
    assert load(squads, FIRST, OCT) == (1, 0, 1)
    assert history(squads, SAKA) == [(CHELSEA, SEP, OCT), (ARSENAL, OCT, None)]


def test_a_transfer_undone_the_same_day_leaves_an_empty_spell(squads):
    load(squads, but({SAKA: entry(SAKA, CHELSEA, 7)}), SEP)
    assert load(squads, FIRST, SEP) == (1, 0, 1)
    assert history(squads, SAKA) == [(ARSENAL, SEP, None), (CHELSEA, SEP, SEP)]  # [SEP, SEP): never at Chelsea


@pytest.mark.parametrize(
    "entries",
    [[e for e in FIRST if e["league_id"] == "PL"], but({PALMER: None}), []],
    ids=["a-league", "a-club", "everything"],
)
def test_a_load_that_empties_a_club_is_refused_and_nothing_changes(squads, entries):
    refused(squads, errors.RaiseException, lambda: load(squads, entries, SEP))
    assert open_rows(squads) == 5


@pytest.mark.parametrize(
    "twice",
    [entry(SAKA, ARSENAL, 11), entry(SAKA, CHELSEA, 7)],
    ids=["same-club-other-number", "two-clubs"],
)
def test_a_player_twice_in_the_load_is_refused(squads, twice):
    refused(squads, errors.RaiseException, lambda: load(squads, [*FIRST, twice], SEP))
    number = squads.execute("select shirt_number from squad_entries where player_id = %s", [SAKA]).fetchone()
    assert (history(squads, SAKA), number) == ([(ARSENAL, AUG, None)], (7,))


def test_a_day_before_the_last_change_is_refused(squads):
    load(squads, but({SAKA: entry(SAKA, CHELSEA, 7)}), SEP)
    refused(squads, errors.RaiseException, lambda: load(squads, FIRST, AUG))
    assert history(squads, SAKA) == [(ARSENAL, AUG, SEP), (CHELSEA, SEP, None)]


def test_a_player_cannot_be_at_two_clubs_at_once(squads):
    query = "insert into squad_entries (player_id, club_id, season_id, league_id) values (%s, %s, %s, 'PL')"
    refused(squads, errors.UniqueViolation, lambda: squads.execute(query, [SAKA, CHELSEA, SEASON]))


@pytest.mark.parametrize(
    "change",
    ["level = 'expert'", "spot = 'striker'", "valid_to = valid_from - 1"],
    ids=["level", "spot", "dates"],
)
def test_impossible_values_are_refused(squads, change):
    query = f"update squad_entries set {change} where player_id = %s"
    refused(squads, errors.CheckViolation, lambda: squads.execute(query, [SAKA]))


@pytest.mark.parametrize("user", [None, BOGDAN], ids=["visitor", "player"])
def test_the_browser_sees_who_plays_where_today(squads, user):
    load(squads, but({SAKA: entry(SAKA, CHELSEA, 7), MBAPPE: None}), SEP)
    as_player(squads, user)
    rows = squads.execute("select name, club, shirt_number from current_squads order by player_id").fetchall()
    assert rows == [
        ("Jude Bellingham", "Real Madrid", 5),
        ("Bukayo Saka", "Chelsea", 7),
        ("Martin Ødegaard", "Arsenal", 8),
        ("Cole Palmer", "Chelsea", 10),
    ]


def test_the_age_changes_on_the_birthday(squads):
    twenty = "(daily_date() - interval '20 years')::date"
    squads.execute(f"update players set date_of_birth = {twenty} where id = %s", [SAKA])  # 20 today
    squads.execute(f"update players set date_of_birth = {twenty} + 1 where id = %s", [PALMER])  # 20 tomorrow
    query = "select player_id, age from current_squads where player_id in (%s, %s) order by player_id"
    assert squads.execute(query, [SAKA, PALMER]).fetchall() == [(SAKA, 20), (PALMER, 19)]


@pytest.mark.parametrize("column", ["level", "tier"])
@pytest.mark.parametrize("user", [None, BOGDAN], ids=["visitor", "player"])
def test_the_browser_cannot_read_the_level_or_the_tier(squads, user, column):
    as_player(squads, user)
    refused(squads, errors.InsufficientPrivilege, lambda: squads.execute(f"select {column} from squad_entries"))


@pytest.mark.parametrize(
    "action",
    [
        "insert into squad_entries (player_id, club_id, season_id, league_id) values (10, 57, '2026-27', 'PL')",
        "update squad_entries set shirt_number = 99",
        "delete from squad_entries",
        "update players set name = 'Altcineva'",
        "insert into clubs (id, name) values (1, 'Club nou')",
        "select update_squads('2026-27', '[]')",
    ],
    ids=["insert", "update", "delete", "rename-player", "new-club", "load"],
)
@pytest.mark.parametrize("user", [None, BOGDAN], ids=["visitor", "player"])
def test_the_browser_cannot_change_the_squads(squads, user, action):
    as_player(squads, user)
    refused(squads, errors.InsufficientPrivilege, lambda: squads.execute(action))
