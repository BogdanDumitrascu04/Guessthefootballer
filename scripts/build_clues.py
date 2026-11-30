"""Builds data/private/2026-27/clues/<league>.json: the two clues of every player in the game.

Clue 1 opens the round for free; clue 2 is a paid hint, like the team and the age. A clue is a list of facts
(a type plus values), never a sentence: the game writes it in the player's language (CLUE_TEXT in common.js).

Bogdan chose the Easy clues and checked the Medium ones in Excel (26-28 Nov 2026); they live in
data/clue_choices.json and every fact in them is checked against the data here. Players without a choice get
clues by the rules he set for their level (docs/DECIZII.md): a first clue that leaves a few names, a second one
that narrows them down, never national-team caps, market values or opinions.

Sources: the season files (the level of each player), the 2025-26 and 2026-27 squads (football-data.org) and the
transfermarkt-datasets tables, which stop in June 2026.

Run from the project folder (after build_season.py), as a module because it reuses build_season.py:
    .venv\\Scripts\\python.exe -m scripts.build_clues
"""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from itertools import pairwise

from scripts.build_season import LEAGUES, PROJECT_DIR, RAW_DIR, load_manual_tm, tm_player, tm_rows

SEASON, LAST_SEASON = "2026-27", "2025-26"
# Private (build_season.py): the clues and the levels they are chosen for never reach the site, only the database.
SEASON_DIR = PROJECT_DIR / "data" / "private" / SEASON
OUT_DIR = SEASON_DIR / "clues"
MANIFEST = PROJECT_DIR / "data" / "manifest.json"
CHOICES = PROJECT_DIR / "data" / "clue_choices.json"
LAST_SEASON_DAYS = ("2025-07-01", "2026-06-30")
DATA_END = "2026-07-06"  # later rows in the transfers table are planned loan returns, not moves
SUMMER_2026 = "2026-05-01"  # a move into a 2026-27 squad is in the data only if it is this recent
MIN_GAMES = 5  # fewer games say little about a season
FEE_BANDS = [0, 5, 10, 20, 40, 70, 100]  # millions of euros; a band, because an exact fee names the player
LEVELS = ("easy", "medium", "hard")
# The most players a pair of clues may leave in the level's list of the same league, and a first clue alone.
LIMIT_BOTH = {"easy": 4, "medium": 8, "hard": 10}
LIMIT_FIRST = {"easy": 8, "medium": 15, "hard": 40}
POSITIONS = {  # Transfermarkt detail -> key in i18n.js
    "Goalkeeper": "goalkeeper",
    "Centre-Back": "centreBack",
    "Left-Back": "leftBack",
    "Right-Back": "rightBack",
    "Defensive Midfield": "defensiveMidfield",
    "Central Midfield": "centralMidfield",
    "Attacking Midfield": "attackingMidfield",
    "Left Midfield": "leftMidfield",
    "Right Midfield": "rightMidfield",
    "Left Winger": "leftWinger",
    "Right Winger": "rightWinger",
    "Centre-Forward": "centreForward",
    "Second Striker": "secondStriker",
}
DEFENDERS = {"centreBack", "leftBack", "rightBack"}
TOP5 = {"GB1": "Premier League", "ES1": "La Liga", "L1": "Bundesliga", "IT1": "Serie A", "FR1": "Ligue 1"}
FULL_SEASON = {"Bundesliga": 34, "Ligue 1": 34}  # league games in a season; the others play 38
# Bogdan's list (26 Nov): a former club is named only if it is one of these; for any other, the league.
BIG_CLUBS = {
    "11": "Arsenal", "281": "Manchester City", "631": "Chelsea", "31": "Liverpool", "985": "Manchester United",
    "148": "Tottenham", "418": "Real Madrid", "131": "Barcelona", "13": "Atlético Madrid", "368": "Sevilla",
    "27": "Bayern", "16": "Dortmund", "15": "Leverkusen", "46": "Inter", "5": "Milan", "506": "Juventus",
    "6195": "Napoli", "12": "Roma", "583": "PSG", "244": "Marseille", "1041": "Lyon", "162": "Monaco",
    "294": "Benfica", "720": "Porto", "610": "Ajax",
}
CLUB_LEAGUE = {  # where each big club plays, so a second clue does not repeat what the first one implies
    **dict.fromkeys(["Arsenal", "Manchester City", "Chelsea", "Liverpool", "Manchester United", "Tottenham"], "Premier League"),
    **dict.fromkeys(["Real Madrid", "Barcelona", "Atlético Madrid", "Sevilla"], "La Liga"),
    **dict.fromkeys(["Bayern", "Dortmund", "Leverkusen"], "Bundesliga"),
    **dict.fromkeys(["Inter", "Milan", "Juventus", "Napoli", "Roma"], "Serie A"),
    **dict.fromkeys(["PSG", "Marseille", "Lyon", "Monaco"], "Ligue 1"),
    "Benfica": "Liga Portugal", "Porto": "Liga Portugal", "Ajax": "Eredivisie",
}
# Champions League winners: club, year, final. The 2019-20 final was in August 2020; the 2026 one is missing
# from the data set (PSG beat Arsenal on penalties, checked online on 26 Nov).
UCL_WINNERS = [
    ("27", 2013, "2013-05-25"), ("418", 2014, "2014-05-24"), ("131", 2015, "2015-06-06"), ("418", 2016, "2016-05-28"),
    ("418", 2017, "2017-06-03"), ("418", 2018, "2018-05-26"), ("31", 2019, "2019-06-01"), ("27", 2020, "2020-08-23"),
    ("631", 2021, "2021-05-29"), ("418", 2022, "2022-05-28"), ("281", 2023, "2023-06-10"), ("418", 2024, "2024-06-01"),
    ("583", 2025, "2025-05-31"), ("583", 2026, "2026-05-30"),
]
# World Cup winners by Transfermarkt ID (squads checked online on 26-27 Nov: ESPN for Spain 2026, Wikipedia for 2022 and 2018).
WORLD_CUP = {
    2026: {"262396", "262749", "561613", "284857", "962110", "176553", "193082", "553875", "466794", "282411", "844637",
           "646740", "357565", "683840", "423440", "350219", "548111", "338424", "937958", "709187", "293385", "398184",
           "351478", "568157", "278359", "935231"},
    2022: {"111873", "355915", "480762", "648195", "534033", "576024", "406625", "206050", "229604", "401578", "424042",
           "131225", "480763", "342385"},
    2018: {"288230", "82442", "281963", "190393", "342229", "353366", "161869", "184892", "205562"},
}
BALLON_DOR = {"27992": 2018, "357565": 2024, "288230": 2025, "132098": 2026}  # Modrić, Rodri, Dembélé, Kane
# Facts that only a person can know (family, a goal in a final...): a choice that uses them must name its source.
MANUAL_TYPES = {"family", "moment", "cleanSheets", "academy", "oneClub", "promoted", "bornYear"}
LEAGUE_NAMES = {  # Transfermarkt competition -> name shown in every language (league names are not translated)
    "GB1": "Premier League",
    "ES1": "LaLiga",
    "L1": "Bundesliga",
    "IT1": "Serie A",
    "FR1": "Ligue 1",
    "NL1": "Eredivisie",
    "PO1": "Liga Portugal",
    "BE1": "Jupiler Pro League",
    "TR1": "Süper Lig",
    "SC1": "Scottish Premiership",
    "A1": "Austrian Bundesliga",
    "C1": "Swiss Super League",
    "DK1": "Danish Superliga",
    "GR1": "Greek Super League",
    "RU1": "Russian Premier League",
    "UKR1": "Ukrainian Premier League",
    "SA1": "Saudi Pro League",
    "MLS1": "MLS",
    "BRA1": "Brasileirão",
    "ARG1": "Liga Profesional Argentina",
    "MEX1": "Liga MX",
    "JAP1": "J1 League",
    "RSK1": "K League 1",
    "AUS1": "A-League",
    "NO1": "Eliteserien",
    "SE1": "Allsvenskan",
    "PL1": "Ekstraklasa",
    "TS1": "Czech First League",
    "SER1": "Serbian SuperLiga",
    "KR1": "HNL",
    "RO1": "SuperLiga",
}
COUNTRIES = {  # Transfermarkt birth country -> ISO code (the browser translates it); UK nations have their own keys
    "England": "GB-ENG",
    "Scotland": "GB-SCT",
    "Wales": "GB-WLS",
    "Northern Ireland": "GB-NIR",
    "France": "FR",
    "Spain": "ES",
    "Germany": "DE",
    "Italy": "IT",
    "Portugal": "PT",
    "Netherlands": "NL",
    "Belgium": "BE",
    "Switzerland": "CH",
    "Austria": "AT",
    "Sweden": "SE",
    "Norway": "NO",
    "Denmark": "DK",
    "Ireland": "IE",
    "Poland": "PL",
    "Czech Republic": "CZ",
    "Croatia": "HR",
    "Serbia": "RS",
    "Bosnia-Herzegovina": "BA",
    "Slovenia": "SI",
    "Slovakia": "SK",
    "Hungary": "HU",
    "Romania": "RO",
    "Greece": "GR",
    "Türkiye": "TR",
    "Ukraine": "UA",
    "Russia": "RU",
    "Georgia": "GE",
    "Albania": "AL",
    "Kosovo": "XK",
    "North Macedonia": "MK",
    "Montenegro": "ME",
    "Finland": "FI",
    "Iceland": "IS",
    "Luxembourg": "LU",
    "Brazil": "BR",
    "Argentina": "AR",
    "Uruguay": "UY",
    "Colombia": "CO",
    "Ecuador": "EC",
    "Venezuela": "VE",
    "Chile": "CL",
    "Paraguay": "PY",
    "Peru": "PE",
    "Mexico": "MX",
    "United States": "US",
    "Canada": "CA",
    "Jamaica": "JM",
    "Morocco": "MA",
    "Algeria": "DZ",
    "Tunisia": "TN",
    "Egypt": "EG",
    "Senegal": "SN",
    "Mali": "ML",
    "Cote d'Ivoire": "CI",
    "Ghana": "GH",
    "Nigeria": "NG",
    "Cameroon": "CM",
    "Guinea": "GN",
    "DR Congo": "CD",
    "Congo": "CG",
    "Gabon": "GA",
    "Burkina Faso": "BF",
    "Angola": "AO",
    "Cape Verde": "CV",
    "Guinea-Bissau": "GW",
    "Gambia": "GM",
    "Sierra Leone": "SL",
    "Togo": "TG",
    "Benin": "BJ",
    "Zambia": "ZM",
    "Zimbabwe": "ZW",
    "South Africa": "ZA",
    "Japan": "JP",
    "Korea, South": "KR",
    "Australia": "AU",
    "New Zealand": "NZ",
    "Iran": "IR",
    "Israel": "IL",
    "Central African Republic": "CF",
    "Equatorial Guinea": "GQ",
    "Mozambique": "MZ",
    "Madagascar": "MG",
    "Comoros": "KM",
    "Mauritania": "MR",
    "Libya": "LY",
    "Haiti": "HT",
    "Dominican Republic": "DO",
    "Cuba": "CU",
    "Curacao": "CW",
    "Suriname": "SR",
    "Martinique": "MQ",
    "Guadeloupe": "GP",
    "French Guiana": "GF",
    "Reunion": "RE",
    "Armenia": "AM",
    "Azerbaijan": "AZ",
    "Belarus": "BY",
    "Bulgaria": "BG",
    "Moldova": "MD",
    "Lithuania": "LT",
    "Latvia": "LV",
    "Estonia": "EE",
    "Cyprus": "CY",
    "Kazakhstan": "KZ",
    "Uzbekistan": "UZ",
    "China": "CN",
    "Philippines": "PH",
    "Indonesia": "ID",
    "Thailand": "TH",
    "Vietnam": "VN",
    "Malaysia": "MY",
    "Kenya": "KE",
    "Uganda": "UG",
    "Tanzania": "TZ",
    "Ethiopia": "ET",
    "Sudan": "SD",
    "Burundi": "BI",
    "Rwanda": "RW",
    "Liberia": "LR",
    "Niger": "NE",
    "Chad": "TD",
    "Costa Rica": "CR",
    "Honduras": "HN",
    "Panama": "PA",
    "Guatemala": "GT",
    "El Salvador": "SV",
    "Bolivia": "BO",
    "Trinidad and Tobago": "TT",
    "Grenada": "GD",
    "Saudi Arabia": "SA",
    "Qatar": "QA",
    "Iraq": "IQ",
    "Syria": "SY",
    "Lebanon": "LB",
    "Jordan": "JO",
}
COUNTRIES.update({"Kuwait": "KW", "Guernsey": "GG", "The Gambia": "GM"})  # spellings the first list missed


def fee_band(euros: float) -> list:
    """[lower, upper] in millions; upper is None for the top band."""
    millions = euros / 1_000_000
    for low, high in pairwise(FEE_BANDS):
        if millions < high:
            return [low, high]
    return [FEE_BANDS[-1], None]


def window(day: str) -> dict:
    """Transfer windows: summer (June-September) and winter (December-February, named after its January)."""
    year, month = int(day[:4]), int(day[5:7])
    if 6 <= month <= 9:
        return {"window": "summer", "year": year}
    if month == 12:
        return {"window": "winter", "year": year + 1}
    if month <= 2:
        return {"window": "winter", "year": year}
    return {"window": "year", "year": year}


def money(value: str) -> float:
    try:
        return float(value or 0)
    except ValueError:
        return 0.0


def league_name(competition: str | None) -> str | None:
    return TOP5.get(competition) or LEAGUE_NAMES.get(competition or "")


def league_before(history: list[tuple], club_id: str, day: str) -> str | None:
    """The league a club played in during the year before a day, from the player's own games.

    A club's league today can differ from the one it played in when the transfer happened.
    """
    year_before = f"{int(day[:4]) - 1}{day[4:]}"
    games = [(d, comp) for d, club, comp in history if club == club_id and year_before <= d < day]
    return max(games)[1] if games else None


def rank_of(value: int, values: Counter) -> list:
    """[place, players with the same number]: ties share a place, as in a league table."""
    return [1 + sum(n for v, n in values.items() if v > value), values[value]]


# The player as the clues see him ----------------------------------------------------------------------------


def titles(cl_games: list, club_games: list) -> list:
    """Champions League wins: he played in the winning campaign and was still at the club when it won."""
    won, previous = [], "2012-07-01"
    for club, year, final in UCL_WINNERS:
        played = [g for g in cl_games if previous < g[0] <= final and g[1] == club]
        before = [g for g in club_games if g[0] <= final]
        if played and before and max(before)[1] == club:
            won.append({"year": year, "club": BIG_CLUBS[club]})
        previous = final
    return won


def joined_current(move: dict, moved: bool, club_games: list) -> bool:
    """The move brought him to his current club: he stayed there all of 2025-26 (his last game in the data is for
    that club), or it is the summer-2026 move that took him to a new one. A move is often to a club he has left since."""
    if moved:
        return move["transfer_date"] >= SUMMER_2026
    return bool(club_games) and max(club_games)[1] == move["to_club_id"]


CLUB_WORDS_LEFT_OUT = {"club", "city", "united", "real", "sporting", "athletic", "olympique", "borussia", "calcio", "football", "hotspur"}


def same_club(transfermarkt: str | None, football_data: str) -> bool:
    """The two sources spell clubs differently ("ES Troyes AC" and "Estac Troyes"): one shared word is enough."""
    def words(name):
        plain = "".join(ch for ch in unicodedata.normalize("NFD", name or "") if not unicodedata.combining(ch)).lower()
        return {w for w in re.split(r"[\s'.\-]+", plain) if len(w) >= 4 and w not in CLUB_WORDS_LEFT_OUT}
    return bool(words(transfermarkt) & words(football_data))


YOUTH = re.compile(r"\b(U\d{2}|Youth|Yth|Jgd|Jugend|Aca|Academy|B|II|Castilla|Atlètic|Mestalla|Madrileño|Next Gen|Primavera|Reserves|Juniors|Juvenil)\b")


def describe_moves(moves: list, history: list, club_league: dict) -> list:
    """Every senior move, oldest first, with what a clue can say about it. A fee of 0 is a free move or a loan:
    the data does not tell them apart, so a clue only says it cost nothing."""
    out = []
    for m in moves:
        fee = money(m["transfer_fee"])
        if m["from_club_id"] == m["to_club_id"] or YOUTH.search(m["from_club_name"] or ""):
            continue  # a youth team moving up, inside the club or between academies
        # The club's league in the year before, from his games there; without any, the club's league today.
        league = league_name(league_before(history, m["from_club_id"], m["transfer_date"])) or league_name(club_league.get(m["from_club_id"]))
        out.append({
            "day": m["transfer_date"], "to": m["to_club_id"], "to_name": m["to_club_name"], "from_id": m["from_club_id"], "from_name": m["from_club_name"],
            "from_big": BIG_CLUBS.get(m["from_club_id"]), "fee": fee_band(fee) if fee > 0 else None, "league": league,
            **window(m["transfer_date"]),
        })
    return out


def profile(fd: dict, entry: dict, slug: str, tm: dict | None, s: dict) -> dict:
    """Everything a clue may use about one player; s holds the tables loaded by load_sources()."""
    p = {"id": fd["id"], "name": entry["name"], "league": slug, "here": LEAGUES_BY_SLUG[slug], "team": entry["team"],
         "level": entry.get("level"), "tm": tm["player_id"] if tm else None}
    p["prev_top5"] = s["fd_club"].get((fd["id"], LAST_SEASON)) is not None
    # Outside a top-5 squad last season he may be a new signing, or the player of a club just promoted, who moved nowhere.
    p["moved"] = p["prev_top5"] and s["fd_club"].get((fd["id"], LAST_SEASON)) != s["fd_club"].get((fd["id"], SEASON))
    if not tm:
        return p
    tid = tm["player_id"]
    country = tm["country_of_birth"].strip()
    citizen = tm["country_of_citizenship"].strip()
    p.update({
        "position": POSITIONS.get(tm["sub_position"]),
        "height": int(money(tm["height_in_cm"])) or None,
        "foot": tm["foot"] if tm["foot"] in ("left", "right", "both") else None,
        "born": COUNTRIES.get(country) if country and country not in (citizen, fd.get("nationality")) else None,
        "birth_year": int(tm["date_of_birth"][:4]) if tm["date_of_birth"] else None,
        "peak": money(tm["highest_market_value_in_eur"]),
        "ucl": s["ucl"][tid],
        "leagues": sorted(TOP5[c] for c in s["leagues"][tid]),
    })
    first = s["first"].get(tid)
    # The data starts in July 2012: only players who were 15 then have their first game in it.
    if first and tm["date_of_birth"][:10] >= "1997-01-01":
        days = (date.fromisoformat(first[0]) - date.fromisoformat(tm["date_of_birth"][:10])).days
        p["debut"] = {"league": TOP5[first[1]], "age": int(days // 365.25)}
    club_games = s["club_games"][tid]
    p["played_for"] = sorted({BIG_CLUBS[c] for c in s["clubs"][tid] if c in BIG_CLUBS})
    moves = describe_moves(sorted(s["transfers"][tid], key=lambda m: m["transfer_date"]), s["history"][tid], s["club_league"])
    p["moves"] = moves
    club = s["team_club"].get(entry["team"])  # the Transfermarkt club of his football-data.org team
    arrived = any(m["day"] >= SUMMER_2026 and (m["to"] == club or same_club(m["to_name"], entry["team"])) for m in moves)
    if not p["prev_top5"]:  # a new signing only if the data has his summer-2026 move to this very club
        p["moved"] = arrived
    last_club = max(club_games)[1] if club_games else None
    if last_club and not arrived and last_club != club:
        # His last game in the data is for another club: he moved after the data ends, and nothing about that move is known.
        p["moved"] = True
        moves = p["moves"] = [m for m in moves if m["day"] >= SUMMER_2026]
    paid = [m for m in moves if m["fee"]]
    latest = moves[-1] if moves else None
    if paid and latest and paid[-1]["to"] == latest["to"]:
        raw = {"transfer_date": paid[-1]["day"], "to_club_id": paid[-1]["to"]}
        if joined_current(raw, p["moved"], club_games):
            p["transfer"] = paid[-1]
    if latest and not latest["fee"] and "transfer" not in p:
        if joined_current({"transfer_date": latest["day"], "to_club_id": latest["to"]}, p["moved"], club_games):
            p["free_move"] = latest
    until = (tm["contract_expiration_date"] or "")[:4]
    p["contract"] = int(until) if until.isdigit() and int(until) >= 2027 and not p["moved"] else None
    stats = {}
    for comp, name in TOP5.items():
        row = s["season"].get((tid, comp))
        if row and row[3] >= MIN_GAMES:
            goals, assists, yellows, games, reds = row
            stats = {"league": name, "games": games, "goals": goals, "assists": assists, "yellows": yellows, "reds": reds,
                     "goals_rank": rank_of(goals, s["tables"][comp][0]), "assists_rank": rank_of(assists, s["tables"][comp][1]),
                     "yellow_rank": rank_of(yellows, s["tables"][comp][2])}
            if p["position"] in DEFENDERS:
                stats["defender_rank"] = rank_of(goals, s["tables"][comp][3])
    p["season"] = stats
    p["ucl_titles"] = titles(s["cl_games"][tid], club_games)
    p["world_cup"] = [year for year, squad in WORLD_CUP.items() if tid in squad]
    p["ballon_dor"] = BALLON_DOR.get(tid)
    return p


LEAGUES_BY_SLUG = {slug: TOP5[c] for c, slug in zip(
    ("GB1", "ES1", "L1", "IT1", "FR1"), ("premier-league", "la-liga", "bundesliga", "serie-a", "ligue-1"))}


def load_sources() -> dict:
    """The profiles of every player in the season files, by league."""
    entries = {}  # football-data.org player -> (league, entry in the season file)
    for code, (slug, _) in LEAGUES.items():
        for e in json.loads((SEASON_DIR / f"{slug}.json").read_text(encoding="utf-8"))["players"]:
            entries[e["id"]] = (slug, e)
    by_birth, by_id = defaultdict(list), {}
    for row in tm_rows("players"):
        by_id[row["player_id"]] = row
        if row["date_of_birth"]:
            by_birth[row["date_of_birth"][:10]].append(row)
    manual = load_manual_tm()
    fd_raw, fd_club = {}, {}
    for code in LEAGUES:
        for season in (LAST_SEASON, SEASON):
            for team in json.loads((RAW_DIR / f"{code}_{season}.json").read_text(encoding="utf-8"))["teams"]:
                for q in team["squad"]:
                    fd_club[(q["id"], season)] = team["id"]
                    if season == SEASON:
                        fd_raw[q["id"]] = q
    links = {pid: tm_player(fd_raw[pid], by_birth, by_id, manual) for pid in entries if pid in fd_raw}
    wanted = {tm["player_id"] for tm in links.values() if tm}
    clubs = list(tm_rows("clubs"))
    club_league = {r["club_id"]: r["domestic_competition_id"] for r in clubs}
    club_ids = set(club_league)  # national teams (World Cup games) are not clubs
    s = {"fd_club": fd_club, "club_league": club_league, "club_name": {r["club_id"]: r["name"] for r in clubs}, "season": {}, "ucl": Counter(), "leagues": defaultdict(set), "first": {},
         "clubs": defaultdict(set), "club_games": defaultdict(list), "history": defaultdict(list),
         "cl_games": defaultdict(list), "transfers": defaultdict(list)}
    season = defaultdict(lambda: [0, 0, 0, 0, 0])  # goals, assists, yellows, games, reds
    start, end = LAST_SEASON_DAYS
    for r in tm_rows("appearances"):
        pid, comp, day, club = r["player_id"], r["competition_id"], r["date"], r["player_club_id"]
        if start <= day <= end and comp in TOP5:
            row = season[(pid, comp)]
            row[0] += int(r["goals"] or 0); row[1] += int(r["assists"] or 0); row[2] += int(r["yellow_cards"] or 0)
            row[3] += 1; row[4] += int(r["red_cards"] or 0)
        if pid not in wanted or club not in club_ids:
            continue
        s["clubs"][pid].add(club)
        s["club_games"][pid].append((day, club))
        if comp in LEAGUE_NAMES or comp in TOP5:
            s["history"][pid].append((day, club, comp))
        if comp == "CL":
            s["ucl"][pid] += 1
            s["cl_games"][pid].append((day, club))
        if comp in TOP5:
            s["leagues"][pid].add(comp)
            if pid not in s["first"] or day < s["first"][pid][0]:
                s["first"][pid] = (day, comp)
    for r in tm_rows("transfers"):
        if r["player_id"] in wanted and r["transfer_date"] <= DATA_END:
            s["transfers"][r["player_id"]].append(r)
            if r["transfer_date"] < "2012-07-01":  # before the games in the data: a later signing counts only if he played
                s["clubs"][r["player_id"]].add(r["to_club_id"])
    s["season"] = dict(season)
    defenders = {k for k, v in by_id.items() if v["position"] == "Defender"}
    s["tables"] = {}
    for comp in TOP5:
        rows = [(pid, v) for (pid, c), v in season.items() if c == comp]
        s["tables"][comp] = (Counter(v[0] for _, v in rows), Counter(v[1] for _, v in rows), Counter(v[2] for _, v in rows),
                             Counter(v[0] for pid, v in rows if pid in defenders))
    # The Transfermarkt club of each football-data.org team: the club most of its players last played for.
    # The two sources spell clubs differently ("Rennes", "Stade Rennais FC"), so names cannot be compared.
    votes = defaultdict(Counter)
    for pid, (slug, e) in entries.items():
        games = s["club_games"].get(links[pid]["player_id"]) if links.get(pid) else None
        if games:
            votes[e["team"]][max(games)[1]] += 1
    s["team_club"] = {team: c.most_common(1)[0][0] for team, c in votes.items()}
    pools = defaultdict(list)
    for pid, (slug, e) in entries.items():
        pools[slug].append(profile(fd_raw.get(pid, {"id": pid}), e, slug, links.get(pid), s))
    return pools


# Facts ---------------------------------------------------------------------------------------------------------
# Each fact carries a "kind" while the clues are chosen (the order of preference); it is dropped from the files.


def facts(p: dict, hard: bool = False) -> list:
    """Every fact a clue may use about one player, true by the data."""
    out = []
    s = p.get("season") or {}
    keeper = p.get("position") == "goalkeeper"
    for year in p.get("world_cup", []):
        out.append({"type": "worldCup", "year": year, "kind": "trophy"})
    if p.get("ballon_dor"):
        out.append({"type": "ballonDor", "year": p["ballon_dor"], "kind": "trophy"})
    won = p.get("ucl_titles") or []
    # In Ligue 1 almost every Easy and Medium player is from PSG: a PSG title there says only the club (Bogdan, 26 Nov).
    if won and not (p["team"] == "Paris Saint Germain" and p["league"] == "ligue-1"):
        fact = {"type": "uclWins", "n": len(won), "kind": "trophy"}
        if len(won) == 1:
            fact["year"] = won[0]["year"]
        out.append(fact)
    if s and not keeper:
        L, g, a = s["league"], s["goals"], s["assists"]
        if s["goals_rank"][0] <= 3 and g >= 8:
            out.append({"type": "goals", "n": g, "league": L, "rank": s["goals_rank"][0], "tie": s["goals_rank"][1] > 1, "kind": "stat"})
        elif s["assists_rank"][0] <= 3 and a >= 6:
            out.append({"type": "assists", "n": a, "league": L, "rank": s["assists_rank"][0], "tie": s["assists_rank"][1] > 1, "kind": "stat"})
        if g >= 3 and a >= 3:
            out.append({"type": "goalsAssists", "goals": g, "assists": a, "league": L, "kind": "stat"})
        elif g >= (3 if p.get("position") in DEFENDERS else 5):
            out.append({"type": "goals", "n": g, "league": L, "kind": "stat"})
        elif a >= 5:
            out.append({"type": "assists", "n": a, "league": L, "kind": "stat"})
        r = s.get("defender_rank")
        if r and r[0] <= 3 and g >= 3:
            out.append({"type": "defenderGoals", "n": g, "league": L, "rank": r[0], "tie": r[1] > 1, "kind": "stat"})
    if s and s["yellow_rank"][0] <= 5 and s["yellows"] >= 8:
        out.append({"type": "yellows", "n": s["yellows"], "league": s["league"], "rank": s["yellow_rank"][0],
                    "tie": s["yellow_rank"][1] > 1, "kind": "cards"})
    if s and s.get("reds", 0) >= 2:
        out.append({"type": "reds", "n": s["reds"], "league": s["league"], "kind": "cards"})
    former = [c for c in p.get("played_for", []) if c != CURRENT.get(p["team"])]
    if former:
        out.append({"type": "playedFor", "clubs": former[:2], "kind": "big"})
    tr = p.get("transfer")
    if tr:
        fact = {"type": "transfer", "window": tr["window"], "year": tr["year"], "kind": "transfer"}
        if tr["from_big"]:
            fact["from"] = tr["from_big"]  # a big club is enough on its own, without the fee (Bogdan, 28 Nov)
        elif tr["league"]:
            fact.update({"league": tr["league"], "same": tr["league"] == p["here"]})
            if tr["fee"][0] >= 10:
                fact["fee"] = tr["fee"]
        elif tr["fee"][0] >= 10:
            fact["fee"] = tr["fee"]
        else:
            fact = None
        if fact:
            out.append(fact)
    fm = p.get("free_move")
    if fm and not tr and (fm["from_big"] or fm["league"]):
        fact = {"type": "transfer", "window": fm["window"], "year": fm["year"], "free": True, "kind": "transfer"}
        if fm["from_big"]:
            fact["from"] = fm["from_big"]
        else:
            fact.update({"league": fm["league"], "same": fm["league"] == p["here"]})
        out.append(fact)
    d = p.get("debut")
    if d and d["age"] <= 18:
        out.append({"type": "debut", "league": d["league"], "age": d["age"], "kind": "debut"})
    if len(p.get("leagues", [])) >= 3:
        out.append({"type": "leagues", "n": len(p["leagues"]), "kind": "career"})
    for other in [x for x in p.get("leagues", []) if x != p["here"]]:
        out.append({"type": "alsoLeague", "league": other, "kind": "league"})
    if s and s["games"] >= FULL_SEASON.get(s["league"], 38):
        out.append({"type": "allGames", "league": s["league"], "kind": "season"})
    if p.get("born"):
        out.append({"type": "born", "country": p["born"], "kind": "born"})
    h = p.get("height")
    if h and (h >= 193 or h <= 170):
        out.append({"type": "height", "cm": h, "kind": "body"})
    if (p.get("peak") or 0) >= 50e6:
        out.append({"type": "peakOver", "min": 100 if p["peak"] >= 100e6 else 70 if p["peak"] >= 70e6 else 50, "kind": "value"})
    if p.get("moved"):
        if not p.get("prev_top5") and not s:
            out.append({"type": "transfer", "window": "summer", "year": 2026, "outside": True, "kind": "misc"})
        elif s and s["league"] != p["here"]:
            out.append({"type": "transfer", "window": "summer", "year": 2026, "league": s["league"], "kind": "misc"})
        elif p.get("prev_top5"):
            out.append({"type": "transfer", "window": "summer", "year": 2026, "changed": True, "kind": "misc"})
    if p.get("foot") in ("left", "both") and p.get("position") not in ("leftBack", "leftWinger", "leftMidfield"):
        out.append({"type": "foot", "foot": p["foot"], "kind": "misc"})
    ucl = p.get("ucl") or 0
    if ucl >= 30:
        out.append({"type": "uclGames", "n": ucl // 10 * 10, "kind": "ucl"})
    elif ucl >= 15:
        out.append({"type": "uclGames", "n": ucl // 5 * 5, "kind": "misc"})
    if hard:
        out += hard_facts(p, out)
    return out


def hard_facts(p: dict, known: list) -> list:
    """Facts almost every player has, for the Hard list (23 Nov: foot and height are the fallback on every level)."""
    out = []
    s = p.get("season") or {}
    L = s.get("league")
    if s and p.get("position") != "goalkeeper":
        if s["goals"] >= 1 and not any(f["type"] in ("goals", "goalsAssists") for f in known):
            out.append({"type": "goals", "n": s["goals"], "league": L, "kind": "stat"})
        if s["assists"] >= 2 and not any(f["type"] in ("assists", "goalsAssists") for f in known):
            out.append({"type": "assists", "n": s["assists"], "league": L, "kind": "stat"})
    if s and s["games"] >= MIN_GAMES:
        out.append({"type": "games", "n": s["games"], "league": L, "kind": "games"})
    d = p.get("debut")
    if d and 19 <= d["age"] <= 21:
        out.append({"type": "debut", "league": d["league"], "age": d["age"], "kind": "debut"})
    if len(p.get("leagues", [])) == 2:
        out.append({"type": "leagues", "n": 2, "kind": "career"})
    if 1 <= (p.get("ucl") or 0) < 15:
        out.append({"type": "uclPlayed", "kind": "ucl"})
    if p.get("contract"):
        out.append({"type": "contract", "until": p["contract"], "kind": "contract"})
    h, f = p.get("height"), p.get("foot")
    if h and f and not (h >= 193 or h <= 170):
        out.append({"type": "footHeight", "foot": f, "cm": h, "kind": "body2"})
    return out


CURRENT = {  # football-data.org club names of the big clubs, so a clue never names the player's own club
    "Arsenal": "Arsenal", "Manchester City": "Manchester City", "Chelsea": "Chelsea", "Liverpool": "Liverpool",
    "Manchester United": "Manchester United", "Tottenham": "Tottenham", "Real Madrid": "Real Madrid", "Barcelona": "Barcelona",
    "Atletico Madrid": "Atlético Madrid", "Sevilla": "Sevilla", "Bayern München": "Bayern", "Borussia Dortmund": "Dortmund",
    "Bayer Leverkusen": "Leverkusen", "Inter": "Inter", "AC Milan": "Milan", "Juventus": "Juventus", "Napoli": "Napoli",
    "AS Roma": "Roma", "Paris Saint Germain": "PSG", "Marseille": "Marseille", "Olympique de Marseille": "Marseille",
    "Lyon": "Lyon", "Olympique Lyonnais": "Lyon", "Monaco": "Monaco",
}


def matches(fact: dict, q: dict) -> bool:
    """Whether another player fits the fact too: the players a clue leaves in the game."""
    s = q.get("season") or {}
    t = fact["type"]
    same_league = s.get("league") == fact.get("league")
    if t == "position":
        return q.get("position") == fact["detail"]
    if t == "goals":
        return same_league and s["goals"] == fact["n"] and ("games" not in fact or s["games"] == fact["games"])
    if t == "assists":
        return same_league and s["assists"] == fact["n"]
    if t == "goalsAssists":
        return same_league and s["goals"] == fact["goals"] and s["assists"] == fact["assists"]
    if t == "defenderGoals":
        return same_league and q.get("position") in DEFENDERS and s["goals"] == fact["n"]
    if t == "yellows":
        return same_league and s["yellows"] == fact["n"]
    if t == "reds":
        return same_league and s["reds"] == fact["n"]
    if t == "allGames":
        return same_league and s["games"] >= FULL_SEASON.get(fact["league"], 38)
    if t == "games":
        return same_league and s["games"] == fact["n"]
    if t == "noYellows":
        return same_league and s["games"] == fact["games"] and s["yellows"] == 0
    if t == "uclWins":
        return len(q.get("ucl_titles") or []) == fact["n"]
    if t == "worldCup":
        return fact["year"] in q.get("world_cup", [])
    if t == "ballonDor":
        return q.get("ballon_dor") == fact["year"]
    if t == "playedFor":
        return set(fact["clubs"]) <= set(q.get("played_for", []))
    if t == "transfer":
        return any(move_fits(fact, m, q) for m in moves_of(q))
    if t == "debut":
        return (q.get("debut") or {}).get("league") == fact["league"] and q["debut"]["age"] <= fact["age"]
    if t == "leagues":
        return len(q.get("leagues", [])) >= fact["n"]
    if t == "alsoLeague":
        return fact["league"] in q.get("leagues", [])
    if t == "born":
        return q.get("born") == fact["country"]
    if t == "height":
        return abs((q.get("height") or 0) - fact["cm"]) <= 1
    if t == "foot":
        return q.get("foot") == fact["foot"]
    if t == "footHeight":
        return q.get("foot") == fact["foot"] and abs((q.get("height") or 0) - fact["cm"]) <= 1
    if t == "peakOver":
        return (q.get("peak") or 0) >= fact["min"] * 1e6
    if t == "uclGames":
        return (q.get("ucl") or 0) >= fact["n"]
    if t == "uclPlayed":
        return (q.get("ucl") or 0) >= 1
    if t == "contract":
        return q.get("contract") == fact["until"]
    if t == "bornYear":
        return q.get("birth_year") == fact["year"]
    return False  # family, a goal in a final...: one player only


def moves_of(q: dict) -> list:
    """The moves a transfer clue can be about: the one that brought him to his club, or his summer-2026 move."""
    out = [m for m in (q.get("transfer"), q.get("free_move")) if m]
    if q.get("moved"):
        out.append({"day": "2026-07-01", **window("2026-07-01"), "from_big": None, "fee": None,
                    "league": (q.get("season") or {}).get("league"), "moved": True, "outside": not q.get("prev_top5") and not q.get("season")})
    return out


def move_fits(fact: dict, m: dict, q: dict, lenient: bool = False) -> bool:
    """lenient: checking a choice, where a league the data does not know (Schalke in 2011) is taken on trust."""
    if fact.get("year") and m["year"] != fact["year"]:
        return False
    if fact.get("window") and m["window"] != fact["window"]:
        return False
    if fact.get("from") and m["from_big"] != fact["from"] and m.get("from_name") != fact["from"]:
        return False
    if fact.get("fee") and m["fee"] != fact["fee"]:
        return False
    if fact.get("free") and m["fee"]:
        return False
    if fact.get("outside") is True and not (m.get("outside") or (m["league"] not in TOP5.values() and (m["league"] or lenient))):
        return False
    if fact.get("league") and fact["league"] != m["league"] and not (lenient and m["league"] is None):
        return False
    if fact.get("changed") and not m.get("moved"):
        return False
    return True


def count(pool: list, clue: list) -> int:
    return sum(all(matches(f, q) for f in clue) for q in pool)


def clubs_of(fact: dict) -> set:
    if fact["type"] == "playedFor":
        return set(fact["clubs"])
    return {fact[k] for k in ("from", "club") if fact.get(k)}


def leagues_of(fact: dict) -> set:
    found = {CLUB_LEAGUE[c] for c in clubs_of(fact) if c in CLUB_LEAGUE}
    if fact["type"] in ("alsoLeague", "transfer") and fact.get("league"):
        found.add(fact["league"])
    return found


def repeats(fact: dict, first: list) -> bool:
    """A second clue that only repeats the first one: the same club, or a league the first clue already gave."""
    clubs, leagues = set(), set()
    for f in first:
        clubs |= clubs_of(f)
        leagues |= leagues_of(f)
    return bool(clubs_of(fact) & clubs) or (fact["type"] == "alsoLeague" and fact["league"] in leagues)


# Choosing the clues ------------------------------------------------------------------------------------------
# Medium (Bogdan's corrections of 28 Nov): the first clue is a concrete fact; market value, birthplace, "also
# played in" and a move are kept for the second one. Hard (26 Nov): a curiosity first, which leaves a crowd.
VAGUE = {"value", "born", "league", "misc", "ucl"}
ORDER = {
    "medium": (["stat", "transfer", "big", "trophy", "debut", "cards", "season", "born", "body", "career", "league", "value", "ucl", "misc"],
               ["trophy", "big", "stat", "transfer", "debut", "cards", "season", "born", "body", "career", "league", "value", "ucl", "misc"]),
    "hard": (["born", "debut", "body", "league", "transfer", "career", "contract", "ucl", "season", "cards", "body2", "misc", "games", "stat", "big", "trophy"],
             ["big", "trophy", "stat", "transfer", "cards", "season", "games", "debut", "born", "body", "career", "league", "ucl", "contract", "body2", "misc"]),
}


def first_band(level: str, c: int) -> int:
    if level == "hard":
        return 0 if 5 <= c <= 25 else 1 if 3 <= c <= 40 else 2 if c <= 2 else 3
    return 0 if 3 <= c <= 10 else 1 if 2 <= c <= 14 else 2 if c == 1 else 3


def second_band(level: str, c: int) -> int:
    if level == "hard":
        return 0 if c <= 2 else 1 if c <= 5 else 2 if c <= 10 else 3
    return 0 if c <= 2 else 1 if c <= 3 else 2 if c <= 8 else 3


def choose(p: dict, pool: list, level: str) -> list:
    """[clue 1, clue 2], each a list of facts; empty when the data knows nothing about the player."""
    level = "medium" if level == "easy" else level  # Easy players all have Bogdan's choices; a new one gets Medium's rules
    order1, order2 = ORDER[level]
    position = {"type": "position", "detail": p["position"]} if p.get("position") else None
    all_facts = [f for f in facts(p, hard=level == "hard") if f["kind"] != "value" or level == "medium"]
    if not all_facts:
        return [[position], []] if position else []
    first = [f for f in all_facts if level != "medium" or f["kind"] not in VAGUE] or all_facts
    options = []
    for f in first:
        for clue in ([f], [position, f]) if position else ([f],):
            c = count(pool, clue)
            options.append(((first_band(level, c), len(clue) > 1, order1.index(f["kind"]), abs(c - (12 if level == "hard" else 6))), clue, f, c))
    options.sort(key=lambda o: o[0])
    _, clue1, main, c1 = options[0]
    best = None
    for f in all_facts:
        if f is main or f == main or repeats(f, clue1) or (f["kind"] == "value" and level == "medium"):
            continue
        c = count(pool, clue1 + [f])
        if c >= c1 > 1:
            continue
        score = (second_band(level, c), f["kind"] == main["kind"], order2.index(f["kind"]), c)
        if best is None or score < best[0]:
            best = (score, [f])
    if position and len(clue1) == 1:
        c = count(pool, clue1 + [position])
        score = (second_band(level, c), False, len(order2), c)
        if c < c1 and (best is None or score < best[0]):
            best = (score, [position])
    if best is None:
        rest = [f for f in all_facts if f is not main and not repeats(f, clue1)]
        plain = [f for f in rest if f["kind"] != "value"]
        if plain:
            best = (None, [plain[0]])
        elif position and len(clue1) == 1:
            best = (None, [position])
        elif rest:
            best = (None, [rest[0]])
    return [clue1, best[1] if best else []]


# Bogdan's choices --------------------------------------------------------------------------------------------


def check(fact: dict, p: dict, source: str | None) -> str | None:
    """Why a chosen fact is not true for the player, or None. Facts only a person knows need a source."""
    t = fact["type"]
    if t in MANUAL_TYPES:
        return None if source else f"{t} needs a source"
    if t == "position":
        return None if p.get("position") == fact["detail"] else f"position is {p.get('position')}"
    if t in ("goals", "assists", "goalsAssists", "defenderGoals", "yellows", "reds", "games", "noYellows", "allGames"):
        if any(fact.get(k) == 0 for k in ("n", "goals", "assists")):
            return "a statistic of 0 says nothing"  # "0 goals, 0 assists" was the clue that started this work
        s = p.get("season") or {}
        if not matches(fact, p):
            return f"the season says {s and {k: s[k] for k in ('league', 'games', 'goals', 'assists', 'yellows')}}"
        ranks = {"goals": "goals_rank", "assists": "assists_rank", "yellows": "yellow_rank", "defenderGoals": "defender_rank"}
        if fact.get("rank") and (s.get(ranks[t]) or [None])[0] != fact["rank"]:
            return f"the place is {s.get(ranks[t])}"
        return None
    if t == "uclWins":
        won = p.get("ucl_titles") or []
        years = {w["year"] for w in won}
        if len(won) != fact["n"] or (fact.get("year") and fact["year"] not in years) or not set(fact.get("years", [])) <= years:
            return f"the titles are {won}"
        if fact.get("club") and fact["club"] not in {w["club"] for w in won}:
            return f"the titles are {won}"
        if fact.get("clubs") and len({w["club"] for w in won}) != fact["clubs"]:
            return f"the titles are {won}"
        return None
    if t == "playedFor":
        missing = [c for c in fact["clubs"] if c not in p.get("played_for", [])]
        return f"no games for {missing}" if missing else None
    if t == "transfer":
        known = moves_of(p) + p.get("moves", [])
        return None if any(move_fits(fact, m, p, lenient=True) for m in known) or fact.get("rival") or fact.get("to") or fact.get("into") \
            else "no such move in the data"
    if t in ("worldCup", "ballonDor", "debut", "leagues", "alsoLeague", "born", "height", "foot", "footHeight", "peakOver",
             "uclGames", "uclPlayed", "contract"):
        if t == "leagues" and len(p.get("leagues", [])) != fact["n"]:
            return f"the leagues are {p.get('leagues')}"
        if t == "debut" and p.get("debut") != {"league": fact["league"], "age": fact["age"]}:
            return f"the debut is {p.get('debut')}"
        return None if matches(fact, p) else f"not true by the data ({t})"
    return f"unknown type {t}"


def load_choices() -> dict:
    if not CHOICES.exists():
        return {}
    return {int(k): v for k, v in json.loads(CHOICES.read_text(encoding="utf-8"))["players"].items()}


def clean(clue: list) -> list:
    return [{k: v for k, v in f.items() if k != "kind"} for f in clue if f]


def build_league(slug: str, pool_all: list, choices: dict) -> tuple[dict, list]:
    """The clue file of one league, and the problems found in the choices."""
    by_level = {level: [p for p in pool_all if p.get("level") == level] for level in LEVELS}
    players, problems = {}, []
    for p in pool_all:
        level = p.get("level") or "hard"
        pool = by_level.get(level) or pool_all
        chosen = choices.get(p["id"])
        if chosen:
            errors = [f"{p['name']}: {why}" for clue in chosen["clues"] for f in clue if (why := check(f, p, chosen.get("source")))]
            problems += errors
            clues = chosen["clues"] if not errors else choose(p, pool, level)
        else:
            clues = choose(p, pool, level)
        if clues:
            both = count(pool, [f for clue in clues for f in clue if f["type"] not in MANUAL_TYPES]) if clues[1] else None
            if both is not None and both > LIMIT_BOTH[level] and not any(f["type"] in MANUAL_TYPES for clue in clues for f in clue):
                problems.append(f"{p['name']}: the two clues still leave {both} players on {level}")
            players[str(p["id"])] = [clean(c) for c in clues if c]
    return {"season": SEASON, "source": "transfermarkt-datasets (CC0), data until June 2026; Bogdan's choices in data/clue_choices.json",
            "players": players}, problems


def update_manifest() -> None:
    """The game asks only for clue files that exist; older seasons have none."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["clueSeasons"] = sorted(set(manifest.get("clueSeasons", [])) | {SEASON})
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    pools = load_sources()
    choices = load_choices()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    all_problems = []
    for code, (slug, name) in LEAGUES.items():
        data, problems = build_league(slug, pools[slug], choices)
        all_problems += problems
        (OUT_DIR / f"{slug}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        chosen = sum(1 for p in pools[slug] if p["id"] in choices)
        print(f"{name:<15} {len(data['players']):>4} players with clues ({chosen} chosen by hand)")
    update_manifest()
    for problem in all_problems:
        print("  check:", problem)
    print(f"Written to {OUT_DIR}; {len(all_problems)} problems in the choices")


if __name__ == "__main__":
    main()
