"""Tests for scripts/build_links.py. No Transfermarkt files: the clubs and players here are made up."""

from collections import Counter

import pytest

from scripts import build_links
from scripts.build_links import (
    KNOWN_PEAK,
    build,
    build_pairs,
    club_level,
    daily_order,
    final_places,
    level_of,
    merge_namesakes,
    minutes_at_clubs,
    search_key,
    squad_stints,
    stints_from_moves,
    top5_clubs,
)

CLUBS = top5_clubs([
    {"club_id": "1", "name": "Real Madrid Club de Fútbol", "domestic_competition_id": "ES1"},
    {"club_id": "2", "name": "Paris Saint-Germain Football Club", "domestic_competition_id": "FR1"},
    {"club_id": "3", "name": "Juventus Football Club", "domestic_competition_id": "IT1"},
    {"club_id": "9", "name": "FC Porto", "domestic_competition_id": "PO1"},
])
STAR = KNOWN_PEAK * 2


def game(player, club, minutes=90, day="2020-01-01"):
    return {"player_id": player, "player_club_id": club, "minutes_played": str(minutes), "date": day}


def move(player, from_club, to_club, day="2020-07-01", names=("From", "To")):
    return {"player_id": player, "from_club_id": from_club, "to_club_id": to_club, "transfer_date": day,
            "from_club_name": names[0], "to_club_name": names[1]}


def test_only_clubs_of_the_top_5_leagues():
    assert set(CLUBS) == {"1", "2", "3"}
    assert CLUBS["2"] == {"name": "Paris Saint-Germain Football Club", "league": "ligue-1"}


def test_minutes_count_only_since_2012_and_only_at_top_5_clubs():
    rows = [game("7", "1"), game("7", "1", 30), game("7", "1", 0), game("7", "9"), game("7", "2", day="2011-05-01")]
    assert minutes_at_clubs(rows, CLUBS) == Counter({("7", "1"): 120})


def test_a_move_counts_for_both_clubs_but_youth_sides_and_old_or_planned_moves_do_not():
    rows = [
        move("7", "1", "2", names=("Real Madrid", "PSG")),
        move("8", "4713", "3"),  # from a youth side: only Juventus counts
        move("9", "1", "3", day="2010-07-01"),
        move("9", "3", "2", day="2030-06-30"),  # a planned loan return, not a move yet
    ]
    stints, names = stints_from_moves(rows, CLUBS)
    assert stints == {("7", "1"), ("7", "2"), ("8", "3")}
    assert names == {"1": "Real Madrid", "2": "PSG", "3": "To"}


def test_a_squad_becomes_the_club_most_of_its_players_were_at():
    tm = {"a": ("10", "1"), "b": ("11", "1"), "c": ("12", "2"), "d": None}  # c moved in from club 2 this summer
    link = lambda p: tm[p["name"]] and {"player_id": tm[p["name"]][0], "current_club_id": tm[p["name"]][1]}
    squads = [{"squad": [{"name": n} for n in "abcd"]}, {"squad": [{"name": "d"}]}]
    assert squad_stints(squads, link, CLUBS) == {("10", "1"), ("11", "1"), ("12", "1")}


def test_a_pair_needs_three_known_players_but_takes_any_player_as_an_answer():
    played = {"1": {"1", "2"}, "2": {"1", "2"}, "3": {"1", "2", "3"}, "4": {"1", "2"}, "5": {"2", "3"}}
    known = {"1": {"1", "2"}, "2": {"1", "2"}, "3": {"1", "2"}, "5": {"2", "3"}}
    peak = {"1": 10, "2": 50, "3": 30, "4": 99}
    pairs = build_pairs(played, known, peak)
    assert pairs == [{"clubs": ["1", "2"], "known": 3, "answers": ["4", "2", "3", "1"]}]


def test_the_days_take_only_easy_pairs_and_always_in_the_same_order():
    pairs = [{"known": k} for k in (3, 5, 9, 4, 6, 12)]
    order = daily_order(pairs)
    assert sorted(order) == [1, 2, 4, 5]
    assert daily_order(pairs) == order


def test_a_name_is_compared_without_accents_dots_or_hyphens():
    assert search_key("Álex López") == search_key("alex lopez")
    assert search_key("Pierre-Emile Højbjerg") == "pierre emile hojbjerg"
    assert search_key("N'Golo Kanté Jr.") == "ngolo kante jr"


def test_players_with_one_name_are_one_entry_the_most_valuable_one():
    players = {"1": {"name": "Vitinha", "peak": 5}, "2": {"name": "Vitinha", "peak": 90},
               "3": {"name": "Pedri", "peak": 80}, "4": {"name": "Álex López", "peak": 3},
               "5": {"name": "Alex Lopez", "peak": 3}}
    assert merge_namesakes(players) == {"1": "2", "2": "2", "3": "3", "4": "4", "5": "4"}


def test_a_namesake_makes_the_name_right_without_a_second_entry():
    players = {str(i): {"name": f"Player {i}", "peak": STAR} for i in range(1, 4)}
    players["4"] = {"name": "Player 3", "peak": 1}  # only he played for club 3
    minutes = Counter({(str(i), c): 900 for i in range(1, 4) for c in ("1", "2")})
    data = build({"clubs": CLUBS, "players": players, "minutes": minutes, "moves": {("4", "1"), ("4", "2")},
                  "squads": set(), "short_names": {}, "places": {}})
    assert data["pairs"] == [["1", "2", ["1", "2", "3"]]]
    assert data["players"] == [["1", "Player 1"], ["2", "Player 2"], ["3", "Player 3"]]


def test_no_pairs_leaves_the_old_file_as_it_was(tmp_path, monkeypatch):
    old = tmp_path / "links.json"
    old.write_text("the good file", encoding="utf-8")
    empty = {"clubs": CLUBS, "players": {}, "minutes": Counter(), "moves": set(), "squads": set(),
             "short_names": {}, "places": {}}
    monkeypatch.setattr(build_links, "OUT_FILE", old)
    monkeypatch.setattr(build_links, "load_sources", lambda: empty)
    with pytest.raises(SystemExit):
        build_links.main()
    assert old.read_text(encoding="utf-8") == "the good file"


def test_build_end_to_end():
    players = {str(i): {"name": f"Player {i}", "peak": STAR} for i in range(1, 6)}
    players["6"] = {"name": "Unknown", "peak": 1_000_000}
    minutes = Counter({(str(i), c): 900 for i in range(1, 4) for c in ("1", "2")})
    minutes[("7", "1")] = 900  # not in the players table: left out
    data = build({
        "clubs": CLUBS, "players": players, "minutes": minutes,
        "moves": {("6", "1"), ("6", "2"), ("4", "3")},  # a loan with no games still makes 6 an answer
        "squads": {("5", "3")},
        "short_names": {"2": "PSG"},
        "places": {"1": 2},  # club 2 was not in the table
    })
    assert data["clubs"] == {"1": ["Real Madrid Club de Fútbol", "la-liga", 1], "2": ["PSG", "ligue-1", 4]}
    assert data["pairs"] == [["1", "2", ["1", "2", "3", "6"]]]
    assert [pid for pid, _ in data["players"]] == ["1", "2", "3", "4", "5", "6"]  # 4 and 5 have one club, but can be typed
    assert data["players"][0] == ["1", "Player 1"]
    assert data["daily"] == []  # three known players are enough for the endless game, not for a day


def match(competition, day, home, home_place, away, away_place, season="2025"):
    return {"competition_id": competition, "season": season, "date": day, "home_club_id": home,
            "home_club_position": str(home_place), "away_club_id": away, "away_club_position": str(away_place)}


def test_the_final_place_is_the_one_after_the_last_league_game_of_the_season():
    winners = [match(code, "2026-05-20", code, 1, f"{code}-last", 2) for code in ("GB1", "ES1", "L1", "IT1", "FR1")]
    rows = [
        match("GB1", "2025-09-01", "GB1", 9, "GB1-last", 1),  # an early table, listed first
        *winners,
        match("GB1", "2026-05-01", "GB1", 4, "GB1-last", 3),  # earlier than the last game, listed after it
        match("CL", "2026-05-30", "GB1", 7, "ES1", 8),  # not a league game
        match("GB1", "2027-05-20", "GB1", 18, "GB1-last", 19, season="2026"),
    ]
    places = final_places(rows)
    assert (places["GB1"], places["GB1-last"]) == (1, 2)
    assert len(places) == 10


def test_a_season_with_a_league_missing_stops_the_script():
    with pytest.raises(ValueError):
        final_places([match("GB1", "2026-05-20", "1", 1, "2", 2)])


@pytest.mark.parametrize("place, level", [(1, 1), (3, 1), (4, 2), (6, 2), (7, 3), (10, 3), (11, 4), (20, 4), (None, 4)])
def test_the_level_of_a_club_follows_its_place(place, level):
    assert club_level(place) == level


def test_a_level_chosen_by_hand_wins_over_the_table():
    places = {"631": 10, "1050": 3, "11": 1}
    assert level_of("631", places) == 1  # Chelsea, moved up
    assert level_of("1050", places) == 3  # Villarreal, moved down
    assert level_of("11", places) == 1  # Arsenal: not chosen by hand, the table decides
    assert level_of("148", {}) == 2  # Tottenham, chosen by hand even without a place
