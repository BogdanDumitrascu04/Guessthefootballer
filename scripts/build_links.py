"""Builds data/links/links.json for the Link game: two clubs, name a player who played for both.

A player "played for" a club of the top 5 leagues when, from July 2012 to June 2026, he
- played at least one minute of an official game for it (transfermarkt-datasets, appearances), or
- moved to or from it (transfers: loans with no games count too), or
- is in its 2026-27 squad (football-data.org, linked to Transfermarkt as in build_season.py).
Youth and reserve sides have club IDs of their own and are not in the top 5 leagues, so they never count.

Any such player is a valid answer. A pair of clubs is only played when at least MIN_KNOWN of them are known
(KNOWN_MINUTES at each club and a peak value of KNOWN_PEAK), so that every pair can be solved.

Players who share a name are one entry in the search box, and the name is right if any of them is an answer:
no list could tell two of them apart without a birth year or a club, which would give a hint.

Each club also gets a level, from its place in the final TABLE_SEASON table (games) unless LEVEL_BY_HAND
names it: the endless game asks about better-known clubs first.

Run from the project folder (after build_season.py), as a module because it reuses build_season.py:
    .venv\\Scripts\\python.exe -m scripts.build_links
"""

import json
import random
import unicodedata
from collections import Counter, defaultdict
from itertools import combinations

from scripts.build_season import LEAGUES, PROJECT_DIR, RAW_DIR, load_manual_tm, tm_player, tm_rows

OUT_FILE = PROJECT_DIR / "data" / "links" / "links.json"
SEASON = "2026-27"
FIRST_DAY = "2012-07-01"
DATA_END = "2026-07-06"  # later rows in the transfers table are planned loan returns, not moves
TOP5 = {"GB1": "premier-league", "ES1": "la-liga", "L1": "bundesliga", "IT1": "serie-a", "FR1": "ligue-1"}
KNOWN_MINUTES = 270  # three full games: a few minutes off the bench do not make a player known at a club
KNOWN_PEAK = 15_000_000
MIN_KNOWN = 3
MIN_KNOWN_DAILY = 5  # the day's pair is the same for everyone, so it must not be a hard one
TABLE_SEASON = "2025"  # 2025-26, as the games table writes it
LEVEL_PLACES = (3, 6, 10)  # last place of levels 1, 2 and 3; level 4 is everyone else
# Bogdan's choice (29 Nov 2026): one season's table does not say how well a club is known.
LEVEL_BY_HAND = {
    "31": 1, "13": 1, "506": 1, "5": 1, "631": 1,  # Liverpool, Atlético Madrid, Juventus, AC Milan, Chelsea
    "148": 2, "762": 2, "379": 2, "29": 2, "368": 2,  # Tottenham, Newcastle, West Ham, Everton, Sevilla
    "826": 3, "1082": 3, "1050": 3,  # Lens, Lille, Villarreal
    # Strasbourg, Toulouse, Lorient, Getafe, Rayo Vallecano, Frankfurt, Mainz, Freiburg, Augsburg
    "667": 4, "415": 4, "1158": 4, "3709": 4, "367": 4, "24": 4, "39": 4, "60": 4, "167": 4,
}
SPECIAL_LETTERS = str.maketrans({"ø": "o", "æ": "ae", "œ": "oe", "ß": "ss", "ł": "l", "đ": "d", "ð": "d", "þ": "th",
                                 "ı": "i"})
SEED = 2026  # a fixed order of days: a rebuild with the same data gives the same calendar
# The short names of the transfers table, except where they are cut too short to read or say the city twice.
CLUB_NAMES = {"13": "Atlético Madrid", "40": "Bordeaux", "667": "Strasbourg", "703": "Nottingham Forest",
              "368": "Sevilla", "3911": "Brest", "1421": "Reims", "749": "Empoli", "1158": "Lorient", "995": "Nantes",
              "1244": "Leganés", "1084": "Málaga", "16795": "Granada", "472": "Las Palmas", "3522": "Spezia",
              "595": "Bastia", "33": "Schalke 04", "3": "Köln"}


def top5_clubs(rows) -> dict[str, dict]:
    """Transfermarkt club ID -> {"name", "league"} for the clubs of the top 5 leagues (relegated ones included)."""
    return {r["club_id"]: {"name": r["name"], "league": TOP5[r["domestic_competition_id"]]}
            for r in rows if r["domestic_competition_id"] in TOP5}


def final_places(rows) -> dict[str, int]:
    """Club ID -> its place after its last league game of TABLE_SEASON.

    The place comes from the source, which already applies each league's tie-break rules and point deductions.
    """
    last = {}
    for r in rows:
        if r["competition_id"] not in TOP5 or r["season"] != TABLE_SEASON:
            continue
        for side in ("home", "away"):
            club, place = r[f"{side}_club_id"], r[f"{side}_club_position"]
            if place and (club not in last or r["date"] > last[club][0]):
                last[club] = (r["date"], int(place))
    # A half-downloaded season would silently put clubs in the wrong level.
    places = Counter(place for _, place in last.values())
    if places[1] != len(TOP5):
        raise ValueError(f"expected {len(TOP5)} league winners in {TABLE_SEASON}, found {places[1]}")
    return {club: place for club, (_, place) in last.items()}


def club_level(place: int | None) -> int:
    """1 (top of the table) to 4; a club that was not in a top 5 league that season has no place and gets 4."""
    if place is not None:
        for level, last_place in enumerate(LEVEL_PLACES, start=1):
            if place <= last_place:
                return level
    return len(LEVEL_PLACES) + 1


def level_of(club: str, places: dict[str, int]) -> int:
    return LEVEL_BY_HAND.get(club) or club_level(places.get(club))


def minutes_at_clubs(rows, clubs: dict) -> Counter:
    """(player ID, club ID) -> minutes played in official games since FIRST_DAY."""
    minutes = Counter()
    for r in rows:
        played = int(r["minutes_played"] or 0)
        if played > 0 and r["player_club_id"] in clubs and FIRST_DAY <= r["date"] <= DATA_END:
            minutes[(r["player_id"], r["player_club_id"])] += played
    return minutes


def stints_from_moves(rows, clubs: dict) -> tuple[set, dict]:
    """((player ID, club ID) pairs, club ID -> its short name in the transfers, like "Man City")."""
    stints, names = set(), defaultdict(Counter)
    for r in rows:
        if not FIRST_DAY <= r["transfer_date"] <= DATA_END or r["from_club_id"] == r["to_club_id"]:
            continue
        for side in ("from", "to"):
            club = r[f"{side}_club_id"]
            if club in clubs:
                stints.add((r["player_id"], club))
                names[club][r[f"{side}_club_name"]] += 1
    return stints, {club: counter.most_common(1)[0][0] for club, counter in names.items()}


def squad_stints(squads: list[dict], link, clubs: dict) -> set:
    """(player ID, club ID) for the 2026-27 squads. A football-data team becomes the Transfermarkt club most of its
    linked players belonged to in the data; a team whose players point nowhere in the top 5 is left out."""
    stints = set()
    for team in squads:
        linked = [(p, link(p)) for p in team["squad"]]
        linked = [(p, tm) for p, tm in linked if tm]
        votes = Counter(tm["current_club_id"] for _, tm in linked if tm["current_club_id"] in clubs)
        if not votes:
            continue
        club = votes.most_common(1)[0][0]
        stints |= {(tm["player_id"], club) for _, tm in linked}
    return stints


def build_pairs(played: dict[str, set], known: dict[str, set], peak: dict[str, float]) -> list[dict]:
    """Every pair of clubs with at least MIN_KNOWN known players in common, with all its valid answers.

    played / known: player ID -> the clubs he played for / is known at. Answers are sorted by peak value, so the
    game shows the famous ones first when it reveals them.
    """
    answers, famous = defaultdict(set), Counter()
    for player, clubs in played.items():
        for pair in combinations(sorted(clubs), 2):
            answers[pair].add(player)
    for player, clubs in known.items():
        for pair in combinations(sorted(clubs), 2):
            famous[pair] += 1
    return [
        {"clubs": list(pair), "known": famous[pair],
         "answers": sorted(answers[pair], key=lambda p: (-peak.get(p, 0), int(p)))}
        for pair in sorted(answers) if famous[pair] >= MIN_KNOWN
    ]


def daily_order(pairs: list[dict]) -> list[int]:
    """The pairs of the day, as indexes in pairs: only easy ones, shuffled so two days in a row seldom look alike."""
    easy = [i for i, pair in enumerate(pairs) if pair["known"] >= MIN_KNOWN_DAILY]
    random.Random(SEED).shuffle(easy)
    return easy


def search_key(name: str) -> str:
    """A name as the search box compares it: the same rules as normalize() in link.js."""
    plain = "".join(c for c in unicodedata.normalize("NFD", name.lower()) if not unicodedata.combining(c))
    plain = plain.translate(SPECIAL_LETTERS)
    return plain.translate(str.maketrans("-", " ", "'’.")).strip()


def merge_namesakes(players: dict[str, dict]) -> dict[str, str]:
    """Player ID -> the ID that stands for his name: the most valuable of those who share it."""
    first = {}
    for pid in sorted(players, key=lambda p: (-players[p]["peak"], int(p))):
        first.setdefault(search_key(players[pid]["name"]), pid)
    return {pid: first[search_key(p["name"])] for pid, p in players.items()}


def club_name(club: str, short_names: dict, clubs: dict) -> str:
    return CLUB_NAMES.get(club) or short_names.get(club) or clubs[club]["name"]


def build(sources: dict) -> dict:
    clubs = sources["clubs"]
    minutes = sources["minutes"]
    stints = set(minutes) | sources["moves"] | sources["squads"]
    played, known = defaultdict(set), defaultdict(set)
    peak = {pid: p["peak"] for pid, p in sources["players"].items()}
    for player, club in stints:
        if player not in sources["players"]:
            continue
        played[player].add(club)
        if minutes[(player, club)] >= KNOWN_MINUTES and peak[player] >= KNOWN_PEAK:
            known[player].add(club)
    pairs = build_pairs(played, known, peak)
    used = sorted({c for pair in pairs for c in pair["clubs"]}, key=int)
    entry = merge_namesakes({pid: sources["players"][pid] for pid in played})
    listed = sorted(set(entry.values()), key=lambda p: (-peak[p], int(p)))
    return {
        "clubs": {c: [club_name(c, sources["short_names"], clubs), clubs[c]["league"],
                      level_of(c, sources["places"])] for c in used},
        # every player with a top-5 club, not only the answers: the search box must not tell who has two clubs.
        # The most valuable first, so the search box offers the famous one of two similar names first.
        "players": [[pid, sources["players"][pid]["name"]] for pid in listed],
        "pairs": [[*pair["clubs"], list(dict.fromkeys(entry[p] for p in pair["answers"]))] for pair in pairs],
        "daily": daily_order(pairs),
    }


def load_squads() -> list[dict]:
    squads = []
    for code in LEAGUES:
        squads += json.loads((RAW_DIR / f"{code}_{SEASON}.json").read_text(encoding="utf-8"))["teams"]
    return squads


def load_sources() -> dict:
    clubs = top5_clubs(tm_rows("clubs"))
    by_birth, by_id = defaultdict(list), {}
    players = {}
    for r in tm_rows("players"):
        by_id[r["player_id"]] = r
        if r["date_of_birth"]:
            by_birth[r["date_of_birth"][:10]].append(r)
        players[r["player_id"]] = {"name": r["name"], "peak": float(r["highest_market_value_in_eur"] or 0)}
    manual = load_manual_tm()
    moves, short_names = stints_from_moves(tm_rows("transfers"), clubs)
    return {
        "clubs": clubs,
        "players": players,
        "minutes": minutes_at_clubs(tm_rows("appearances"), clubs),
        "moves": moves,
        "short_names": short_names,
        "places": final_places(tm_rows("games")),
        "squads": squad_stints(load_squads(), lambda p: tm_player(p, by_birth, by_id, manual), clubs),
    }


def main() -> None:
    data = build(load_sources())
    if not data["pairs"]:
        raise SystemExit("No pair of clubs came out of the data: links.json was left as it was.")
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    answers = [len(pair[2]) for pair in data["pairs"]]
    print(f"{len(data['pairs'])} pairs of clubs ({len(data['daily'])} for the days), {len(data['clubs'])} clubs, "
          f"{len(data['players'])} players in the search box; answers per pair: "
          f"{min(answers)}-{max(answers)}, median {sorted(answers)[len(answers) // 2]}")
    print(f"Written to {OUT_FILE.relative_to(PROJECT_DIR)} ({OUT_FILE.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
