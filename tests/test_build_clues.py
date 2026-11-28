"""Tests for scripts/build_clues.py. No internet, no Transfermarkt files: the players here are made up."""

from scripts.build_clues import (
    build_league,
    check,
    choose,
    count,
    describe_moves,
    facts,
    fee_band,
    joined_current,
    league_before,
    move_fits,
    titles,
    window,
)

# Lille (1082) played in Ligue 1 the year before the moves below; club 999 has no league games in the data
HISTORY = [("2025-03-01", "1082", "FR1"), ("2024-11-01", "1082", "FR1")]


def season(**changes):
    row = {"league": "Premier League", "games": 30, "goals": 0, "assists": 0, "yellows": 2, "reds": 0,
           "goals_rank": [200, 150], "assists_rank": [200, 150], "yellow_rank": [150, 60]}
    return {**row, **changes}


def player(pid=1, **changes):
    row = {"id": pid, "name": f"Player {pid}", "league": "premier-league", "here": "Premier League", "team": "Brentford",
           "level": "medium", "tm": str(pid), "position": "centralMidfield", "height": 180, "foot": "right", "born": None,
           "birth_year": 1999, "peak": 10e6, "ucl": 0, "leagues": ["Premier League"], "played_for": [], "moves": [],
           "season": season(), "ucl_titles": [], "world_cup": [], "ballon_dor": None, "moved": False, "prev_top5": True,
           "contract": None}
    return {**row, **changes}


def move(day, fee="0.000", from_club="1082", to_club="11", from_name="Lille"):
    return {"transfer_date": day, "transfer_fee": fee, "from_club_id": from_club, "to_club_id": to_club, "from_club_name": from_name,
            "to_club_name": "Arsenal"}


def test_fees_become_bands_that_do_not_name_the_player():
    assert fee_band(116_000_000) == [100, None]
    assert fee_band(45_000_000) == [40, 70]
    assert fee_band(3_000_000) == [0, 5]
    assert fee_band(10_000_000) == [10, 20]


def test_transfer_windows():
    assert window("2025-08-30") == {"window": "summer", "year": 2025}
    assert window("2025-12-28") == {"window": "winter", "year": 2026}
    assert window("2026-01-15") == {"window": "winter", "year": 2026}
    assert window("2026-04-01") == {"window": "year", "year": 2026}


def test_the_league_comes_from_the_games_before_the_move():
    assert league_before(HISTORY, "1082", "2025-08-01") == "FR1"
    assert league_before(HISTORY, "1082", "2023-08-01") is None  # no games in the year before
    assert league_before(HISTORY, "999", "2025-08-01") is None


def test_moves_leave_out_youth_teams_and_fall_back_on_the_clubs_league_today():
    moves = describe_moves([move("2020-07-01", "", "70", "71", "Chelsea U18"), move("2025-08-01", "45000000"),
                            move("2026-07-01", "", "999", "11", "Brighton")], HISTORY, {"999": "GB1"})
    assert [(m["day"], m["league"], m["fee"]) for m in moves] == [("2025-08-01", "Ligue 1", [40, 70]), ("2026-07-01", "Premier League", None)]


def test_a_move_counts_only_if_it_brought_him_to_his_club():
    games = [("2026-05-10", "11"), ("2025-12-01", "11")]
    assert joined_current({"transfer_date": "2023-07-01", "to_club_id": "11"}, moved=False, club_games=games)
    # he left that club since, on loan or for good: the move is about his old club
    assert not joined_current({"transfer_date": "2023-07-01", "to_club_id": "31"}, moved=False, club_games=games)
    # a new club for 2026-27: only the summer-2026 move is about it
    assert not joined_current({"transfer_date": "2023-07-01", "to_club_id": "11"}, moved=True, club_games=games)
    assert joined_current({"transfer_date": "2026-06-20", "to_club_id": "77"}, moved=True, club_games=games)


def test_a_champions_league_title_needs_games_in_the_campaign_and_the_club_at_the_end():
    cl = [("2023-03-14", "281"), ("2022-09-06", "281")]
    assert titles(cl, cl + [("2023-05-28", "281")]) == [{"year": 2023, "club": "Manchester City"}]
    # loaned away in January: he played in the campaign, but was elsewhere when it was won
    assert titles(cl, cl + [("2023-05-28", "27")]) == []


def test_a_season_of_nothing_gives_no_statistic():
    found = {f["type"] for f in facts(player(season=season(goals=0, assists=0)))}
    assert not found & {"goals", "assists", "goalsAssists"}


def test_a_statistic_of_zero_or_a_wrong_number_is_refused():
    p = player(season=season(goals=7, assists=0))
    assert check({"type": "goals", "n": 7, "league": "Premier League"}, p, None) is None
    assert check({"type": "goals", "n": 0, "league": "Premier League"}, p, None) == "a statistic of 0 says nothing"
    assert check({"type": "goals", "n": 8, "league": "Premier League"}, p, None).startswith("the season says")
    assert check({"type": "goals", "n": 7, "league": "Serie A"}, p, None).startswith("the season says")


def test_a_former_club_needs_games_there():
    p = player(played_for=["Ajax"])
    assert check({"type": "playedFor", "clubs": ["Ajax"]}, p, None) is None
    assert check({"type": "playedFor", "clubs": ["Ajax", "Juventus"]}, p, None) == "no games for ['Juventus']"


def test_facts_only_a_person_knows_need_a_source():
    fact = {"type": "family", "relation": "brother", "name": "Jude Bellingham"}
    assert check(fact, player(), None) == "family needs a source"
    assert check(fact, player(), "Wikipedia") is None


def test_a_league_the_data_does_not_know_is_trusted_only_when_checking_a_choice():
    fact = {"type": "transfer", "league": "Bundesliga", "year": 2011}
    unknown = {"year": 2011, "window": "summer", "from_big": None, "fee": [20, 40], "league": None}
    assert not move_fits(fact, unknown, {})
    assert move_fits(fact, unknown, {}, lenient=True)


def test_psg_titles_say_only_the_club_in_ligue_1():
    won = [{"year": 2025, "club": "PSG"}, {"year": 2026, "club": "PSG"}]
    at_psg = player(team="Paris Saint Germain", league="ligue-1", here="Ligue 1", ucl_titles=won)
    assert "uclWins" not in {f["type"] for f in facts(at_psg)}
    assert "uclWins" in {f["type"] for f in facts(player(team="Aston Villa", ucl_titles=won))}


def test_the_medium_first_clue_is_concrete():
    # market value, birthplace and "also played in" stay for the second clue (Bogdan, 28 Nov)
    p = player(peak=80e6, born="FR", leagues=["Premier League", "Bundesliga"], season=season(goals=9, assists=4))
    pool = [p] + [player(i, season=season(goals=i % 7, assists=4)) for i in range(2, 12)]
    first, second = choose(p, pool, "medium")
    assert {f["type"] for f in first} - {"position"} == {"goalsAssists"}
    assert second and second[0]["type"] != "peakOver"


def test_the_second_clue_does_not_repeat_the_first_club():
    p = player(played_for=["Chelsea"], transfer={"day": "2025-07-01", "year": 2025, "window": "summer", "from_big": "Chelsea",
                                                 "fee": [40, 70], "league": "Premier League"})
    pool = [p] + [player(i) for i in range(2, 9)]
    first, second = choose(p, pool, "medium")
    named = [f for clue in (first, second) for f in clue if "Chelsea" in (f.get("from"), *f.get("clubs", []))]
    assert len(named) == 1


def test_two_clues_that_leave_too_many_players_are_reported():
    pool = [player(i, level="easy", position="centreBack") for i in range(1, 7)]
    vague = {1: {"clues": [[{"type": "position", "detail": "centreBack"}], [{"type": "foot", "foot": "right"}]]}}
    _, problems = build_league("premier-league", pool, vague)
    assert problems == ["Player 1: the two clues still leave 6 players on easy"]
    assert count(pool, vague[1]["clues"][0]) == 6


def test_every_player_with_facts_gets_two_clues():
    pool = [player(i, level="hard", height=170 + i, season=season(goals=i, games=10 + i)) for i in range(1, 30)]
    data, problems = build_league("premier-league", pool, {})
    assert problems == []
    assert all(len(clues) == 2 for clues in data["players"].values())
    assert not any("kind" in f for clues in data["players"].values() for clue in clues for f in clue)


def sources(team_club="11", last_club="11", moves=(), in_last_season=True):
    """The tables profile() reads, for one made-up player (Transfermarkt 7, football-data.org 1)."""
    from collections import Counter, defaultdict

    s = {"fd_club": {(1, "2026-27"): 57}, "ucl": Counter(), "leagues": defaultdict(set), "first": {},
         "club_games": defaultdict(list, {"7": [("2026-05-10", last_club)]}), "clubs": defaultdict(set),
         "transfers": defaultdict(list, {"7": list(moves)}), "history": defaultdict(list), "club_league": {},
         "team_club": {"Arsenal": team_club}, "season": {}, "tables": {}, "cl_games": defaultdict(list), "club_name": {}}
    if in_last_season:
        s["fd_club"][(1, "2025-26")] = 57
    return s


TM_ROW = {"player_id": "7", "country_of_birth": "France", "country_of_citizenship": "France", "sub_position": "Centre-Back",
          "height_in_cm": "185", "foot": "right", "date_of_birth": "1999-01-01 00:00:00", "highest_market_value_in_eur": "0",
          "contract_expiration_date": "2029-06-30"}
ENTRY = {"name": "Player 1", "team": "Arsenal", "level": "hard"}


def test_the_player_of_a_promoted_club_has_moved_nowhere():
    from scripts.build_clues import profile
    p = profile({"id": 1}, ENTRY, "premier-league", TM_ROW, sources(in_last_season=False))
    assert p["moved"] is False
    assert not [f for f in facts(p) if f.get("outside")]


def test_a_new_signing_needs_his_move_to_this_club_in_the_data():
    from scripts.build_clues import profile
    summer = move("2026-07-01", "30000000", from_club="300", to_club="11", from_name="Celtic")
    p = profile({"id": 1}, ENTRY, "premier-league", TM_ROW, sources(last_club="300", moves=[summer], in_last_season=False))
    assert p["moved"] and p["transfer"]["year"] == 2026


def test_a_move_after_the_data_ends_leaves_no_transfer_clue():
    from scripts.build_clues import profile
    old = move("2023-07-01", "30000000", from_club="200", to_club="300", from_name="Hearts")  # bought by Celtic, still there
    p = profile({"id": 1}, ENTRY, "premier-league", TM_ROW, sources(last_club="300", moves=[old]))
    assert p["moved"] and "transfer" not in p and p["contract"] is None
