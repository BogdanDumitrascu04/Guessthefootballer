"""Loads the season's squads into the database: the clubs, the players and one row per player and club.

The source is the files the site already uses, so the database shows what the game shows:
- data/seasons/<season>/<league>.json: who is in the game, with number, position, tier, level and the search name;
- data/raw/<code>_<season>.json (football-data.org): each player's club, by ID, and his date of birth;
- data/album/: the exact position and the club names the game shows.
A transfer closes the old row and opens a new one: update_squads() in sql/squads.sql.

Run from the project folder, after build_season.py and build_album.py; the site's database unless --db says otherwise:
    .venv\\Scripts\\python.exe -m scripts.load_squads
    .venv\\Scripts\\python.exe -m scripts.load_squads --db GTF_APP_DB_URL
"""

import argparse
import json
import os
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import psycopg
from dotenv import load_dotenv

from scripts.build_album import SPOTS
from scripts.build_season import LEAGUES, PROJECT_DIR, RAW_DIR, SEASON

ALBUM_DIR = PROJECT_DIR / "data" / "album"

CLUBS_SQL = """
    insert into clubs (id, name, short_name, tla)
    select * from jsonb_to_recordset(%s::jsonb) as c (id integer, name text, short_name text, tla text)
    on conflict (id) do update set name = excluded.name, short_name = excluded.short_name, tla = excluded.tla
"""
PLAYERS_SQL = """
    insert into players (id, name, date_of_birth, nationality)
    select * from jsonb_to_recordset(%s::jsonb) as p (id integer, name text, date_of_birth date, nationality text)
    on conflict (id) do update
    set name = excluded.name, date_of_birth = excluded.date_of_birth, nationality = excluded.nationality
"""


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def squads(raw: dict, season: dict, album: dict, spots: dict) -> tuple[list, list, list, list]:
    """(clubs, players, entries, notes) from the files of each league, keyed by football-data code (PL, PD...).

    raw: football-data.org; season: the game's file; album: data/album/index.json; spots: player ID -> album spot.
    Everything is joined by ID. A data problem stops the load instead of guessing.
    """
    clubs, born, club_in = {}, {}, {}
    for code, data in raw.items():
        club_in[code] = {}
        for team in data["teams"]:
            shown = album["clubs"].get(str(team["id"]), {})
            clubs[team["id"]] = {
                "id": team["id"],
                "name": team["name"],
                "short_name": shown.get("name", team["shortName"]),
                "tla": shown.get("code", team["tla"]),
            }
            for p in team["squad"]:
                if p["id"] in club_in[code]:
                    raise ValueError(f"{p['name']} ({p['id']}) e în două loturi din {code}")
                club_in[code][p["id"]] = team["id"]
                born[p["id"]] = p

    entries, notes = {}, []
    for code, league in season.items():
        for p in league["players"]:
            if p["id"] not in club_in[code]:
                raise ValueError(f"{p['name']} ({p['id']}) e în joc, dar nu în loturile football-data din {code}")
            spot = spots.get(p["id"])
            entry = {
                "player_id": p["id"],
                "club_id": club_in[code][p["id"]],
                "league_id": code,
                "position": p["position"],
                "spot": spot if spot in SPOTS else None,  # the album falls back to the line: not an exact position
                "shirt_number": p["number"],
                "tier": p["tier"],
                "level": p["level"],
                "display_name": p["name"],
            }
            other = entries.get(p["id"])
            if other is None:
                entries[p["id"]] = entry
                continue
            # Two squads: as in the album, the shirt number says which is his current club.
            if (other["shirt_number"] is None) == (entry["shirt_number"] is None):
                raise ValueError(f"{p['name']} ({p['id']}) e în două loturi și numărul nu poate decide")
            kept, dropped = (entry, other) if other["shirt_number"] is None else (other, entry)
            entries[p["id"]] = kept
            notes.append(
                f"{p['name']}: în două loturi, rămâne la {clubs[kept['club_id']]['short_name']} (are număr),"
                f" nu la {clubs[dropped['club_id']]['short_name']}"
            )

    names = Counter((e["league_id"], e["display_name"].casefold()) for e in entries.values())
    repeated = sorted(name for (_, name), n in names.items() if n > 1)
    if repeated:
        raise ValueError(f"Același nume de două ori într-o ligă: {', '.join(repeated)}")

    players = [
        {
            "id": player_id,
            "name": born[player_id]["name"],
            "date_of_birth": (born[player_id].get("dateOfBirth") or "")[:10] or None,
            "nationality": born[player_id].get("nationality"),
        }
        for player_id in entries
    ]
    return list(clubs.values()), players, list(entries.values()), notes


def from_files() -> tuple[list, list, list, list]:
    """The files of the season: the game's, football-data.org's (data/raw) and the album's."""
    raw = {code: read(RAW_DIR / f"{code}_{SEASON}.json") for code in LEAGUES}
    season = {code: read(PROJECT_DIR / "data" / "seasons" / SEASON / f"{name}.json") for code, (name, _) in LEAGUES.items()}
    album = read(ALBUM_DIR / "index.json")
    spots = {card["id"]: card["spot"] for path in (ALBUM_DIR / "clubs").glob("*.json") for card in read(path)["cards"]}
    return squads(raw, season, album, spots)


def write(conn: psycopg.Connection, season_id: str, clubs: list, players: list, entries: list,
          day: date | None = None) -> tuple[int, int, int]:
    """(opened, changed, closed). Clubs and players first: the squad rows point to them. No day: today in Romania."""
    conn.execute(CLUBS_SQL, [json.dumps(clubs)])
    conn.execute(PLAYERS_SQL, [json.dumps(players)])
    return conn.execute(
        "select * from update_squads(%s, %s::jsonb, coalesce(%s::date, daily_date()))",
        [season_id, json.dumps(entries), day],
    ).fetchone()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Încarcă loturile sezonului în bază.")
    parser.add_argument("--db", default="SUPABASE_DB_URL", help="numele adresei bazei în .env")
    args = parser.parse_args()

    clubs, players, entries, notes = from_files()
    load_dotenv(PROJECT_DIR / ".env")
    url = os.environ.get(args.db)
    if not url:
        sys.exit(f"Lipsește {args.db} în .env")
    with psycopg.connect(url) as conn:  # commits on success, rolls back on error: a load is all or nothing
        opened, changed, closed = write(conn, SEASON, clubs, players, entries)

    for note in notes:
        print(note)
    print(f"{SEASON}: {len(entries)} jucători, {len(clubs)} cluburi.")
    print(f"Rânduri noi: {opened} · corectate: {changed} · închise: {closed}")


if __name__ == "__main__":
    main()
