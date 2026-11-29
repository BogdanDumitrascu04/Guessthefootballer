"""Tests for the files part of scripts/load_squads.py: what goes into the database. No internet, no database."""

import copy

import pytest

from scripts.build_season import RAW_DIR, SEASON
from scripts.load_squads import clue_rows, from_files, squads


def player(player_id, name, number, level="medium"):
    return {"id": player_id, "name": name, "team": "?", "position": "Forward", "age": 25, "number": number,
            "nationality": "France", "photo": None, "tier": 3, "level": level}


def member(player_id, name):
    return {"id": player_id, "name": name, "position": "Offence", "dateOfBirth": "2001-09-05", "nationality": "France"}


def team(club_id, name, short, tla, *squad):
    return {"id": club_id, "name": name, "shortName": short, "tla": tla, "squad": list(squad)}


RAW = {
    "PL": {"teams": [
        team(57, "Arsenal FC", "Arsenal", "ARS", member(7, "Bukayo Saka"), member(99, "Not In The Game")),
        team(1076, "Coventry City FC", "Coventry City", "COV", member(80175, "Yann Gboho")),
    ]},
    "FL1": {"teams": [team(511, "Toulouse FC", "Toulouse", "TFC", member(80175, "Yann Gboho"))]},
}
SEASON_FILES = {
    "PL": {"players": [player(7, "Bukayo Saka", 7), player(80175, "Yann Gboho", 34)]},
    "FL1": {"players": [player(80175, "Yann Gboho", None, level=None)]},
}
ALBUM = {"clubs": {"57": {"name": "Arsenal", "code": "ARS"}, "1076": {"name": "Coventry", "code": "COV"}}}
SPOTS = {7: "rightWinger", 80175: "midfielder"}


def load(raw=RAW, season=SEASON_FILES, spots=SPOTS):
    clubs, players, entries, notes = squads(raw, season, ALBUM, spots)
    return {c["id"]: c for c in clubs}, {p["id"]: p for p in players}, {e["player_id"]: e for e in entries}, notes


def test_each_player_gets_the_club_of_his_squad_by_id():
    _, _, entries, _ = load()
    assert (entries[7]["club_id"], entries[7]["league_id"], entries[7]["shirt_number"]) == (57, "PL", 7)


def test_only_the_players_of_the_game_are_loaded():
    _, players, entries, _ = load()
    assert sorted(players) == sorted(entries) == [7, 80175]


def test_a_player_in_two_squads_stays_where_he_has_a_number():
    _, _, entries, notes = load()
    assert entries[80175]["club_id"] == 1076
    assert notes == ["Yann Gboho: în două loturi, rămâne la Coventry (are număr), nu la Toulouse"]


def test_two_squads_and_two_numbers_stop_the_load():
    season = copy.deepcopy(SEASON_FILES)
    season["FL1"]["players"][0]["number"] = 9
    with pytest.raises(ValueError, match="Gboho"):
        load(season=season)


def test_a_player_of_the_game_missing_from_the_squads_stops_the_load():
    season = copy.deepcopy(SEASON_FILES)
    season["PL"]["players"].append(player(123, "Nowhere Man", 5))
    with pytest.raises(ValueError, match="Nowhere Man"):
        load(season=season)


def test_the_same_search_name_twice_in_a_league_stops_the_load():
    raw = copy.deepcopy(RAW)
    raw["PL"]["teams"][0]["squad"].append(member(8, "Bukayo Saka"))
    season = copy.deepcopy(SEASON_FILES)
    season["PL"]["players"].append(player(8, "Bukayo Saka", 8))
    with pytest.raises(ValueError, match="bukayo saka"):
        load(raw=raw, season=season)


def test_a_line_of_the_pitch_is_not_an_exact_position():
    _, _, entries, _ = load()
    assert (entries[7]["spot"], entries[80175]["spot"]) == ("rightWinger", None)


def test_the_player_keeps_his_name_and_birth_date_from_the_source():
    season = copy.deepcopy(SEASON_FILES)
    season["PL"]["players"][0]["name"] = "Bukayo Saka (Arsenal)"  # the search name, as build_season.py writes it
    _, players, entries, _ = load(season=season)
    assert (players[7]["name"], players[7]["date_of_birth"]) == ("Bukayo Saka", "2001-09-05")
    assert entries[7]["display_name"] == "Bukayo Saka (Arsenal)"


def test_the_nationality_also_gets_the_albums_country_code():
    _, players, _, _ = load()
    assert (players[7]["nationality"], players[7]["country"]) == ("France", "FR")


def test_only_the_clues_of_the_players_loaded_are_kept():
    _, _, entries, _ = load()
    clues = {"PL": {"players": {"7": [["first"], ["second"]], "99": [["not in the game"]]}}, "FL1": {"players": {}}}
    assert clue_rows(clues, list(entries.values())) == [{"player_id": 7, "clues": [["first"], ["second"]]}]


def test_a_club_takes_the_name_the_game_shows_or_else_the_source_name():
    clubs, _, _, _ = load()
    assert (clubs[1076]["short_name"], clubs[511]["short_name"]) == ("Coventry", "Toulouse")


@pytest.mark.skipif(not (RAW_DIR / f"PL_{SEASON}.json").exists(), reason="lipsesc loturile descărcate (data/raw)")
def test_the_real_files_give_one_row_per_player_of_the_game():
    clubs, players, entries, clues, _ = from_files()
    club_ids = {c["id"] for c in clubs}
    assert len(entries) == len(players) == len({e["player_id"] for e in entries})
    assert all(e["club_id"] in club_ids for e in entries)
    assert all(p["date_of_birth"] and p["country"] for p in players)
    assert clues and {c["player_id"] for c in clues} <= {e["player_id"] for e in entries}
