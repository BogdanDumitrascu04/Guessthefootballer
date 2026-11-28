"""Tests for scripts/build_links.py. No Transfermarkt files: the clubs and players here are made up."""

from collections import Counter

from scripts.build_links import (
    KNOWN_PEAK,
    build,
    build_pairs,
    daily_order,
    minutes_at_clubs,
    shown_names,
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


def test_two_players_with_one_name_get_their_birth_year():
    names = shown_names({"1": {"name": "Danilo", "born": "1991-07-15"}, "2": {"name": "Danilo", "born": "2001-04-29"},
                         "3": {"name": "Pedri", "born": "2002-11-25"}})
    assert names == {"1": "Danilo (1991)", "2": "Danilo (2001)", "3": "Pedri"}


def test_build_end_to_end():
    players = {str(i): {"name": f"Player {i}", "born": "1995-01-01", "peak": STAR} for i in range(1, 6)}
    players["6"] = {"name": "Unknown", "born": "", "peak": 1_000_000}
    minutes = Counter({(str(i), c): 900 for i in range(1, 4) for c in ("1", "2")})
    minutes[("7", "1")] = 900  # not in the players table: left out
    data = build({
        "clubs": CLUBS, "players": players, "minutes": minutes,
        "moves": {("6", "1"), ("6", "2"), ("4", "3")},  # a loan with no games still makes 6 an answer
        "squads": {("5", "3")},
        "short_names": {"2": "PSG"},
    })
    assert data["clubs"] == {"1": ["Real Madrid Club de Fútbol", "la-liga"], "2": ["PSG", "ligue-1"]}
    assert data["pairs"] == [["1", "2", ["1", "2", "3", "6"]]]
    assert [pid for pid, _ in data["players"]] == ["1", "2", "3", "4", "5", "6"]  # 4 and 5 have one club, but can be typed
    assert data["players"][0] == ["1", "Player 1"]
    assert data["daily"] == []  # three known players are enough for the endless game, not for a day
