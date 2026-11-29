-- The squads over time: who plays where, from which day to which day. A transfer closes the old row and opens a new
-- one, so a round can always be checked against the squads of the day it was played.
-- Runs after daily_players.sql (daily_date()). Safe to run again.

-- A row covers [valid_from, valid_to): valid_to is the first day he is no longer at the club; null: still there.
alter table squad_entries add column if not exists valid_from date not null default current_date;
alter table squad_entries add column if not exists valid_to date;
alter table squad_entries add column if not exists spot text check (spot in (
    'goalkeeper', 'leftBack', 'centreBack', 'rightBack', 'defensiveMidfield', 'leftMidfield', 'centralMidfield',
    'rightMidfield', 'attackingMidfield', 'leftWinger', 'secondStriker', 'centreForward', 'rightWinger'
));  -- the exact position; null when the sources only give the line (position)
-- Who can be hidden on Easy, Medium or Hard (data/fame.csv); null: never hidden. Not the card's tier.
alter table squad_entries add column if not exists level text check (level in ('easy', 'medium', 'hard'));
alter table squad_entries add column if not exists display_name text;  -- unique in its league: "Raúl (Osasuna)"

alter table squad_entries drop constraint if exists squad_entries_dates_check;
alter table squad_entries add constraint squad_entries_dates_check check (valid_to >= valid_from);

-- One club at a time: two open rows for the same player and season would be two answers to "where does he play?".
create unique index if not exists squad_entries_one_club_at_a_time on squad_entries (player_id, season_id)
    where valid_to is null;

-- The nationality as the album's country code, so that a round (rounds.sql) counts two spellings of one country
-- ("Congo DR", "DR Congo") as the same, like countries.js in the browser.
alter table players add column if not exists country text;

-- The two clues of each player and season (build_clues.py), loaded by scripts/load_squads.py. Read only through
-- a round: knowing whose clue it is would give the hidden player away.
create table if not exists player_clues (
    player_id integer not null references players (id),
    season_id text    not null references seasons (id),
    clues     jsonb   not null check (jsonb_typeof(clues) = 'array'), -- [first clue, second clue], each a list of facts
    primary key (player_id, season_id)
);

alter table player_clues enable row level security;
revoke all on player_clues from anon, authenticated;

-- The browser may read the squads, players and clubs (the search needs them, visitors included), never change them.
-- Only the columns listed: the level stays on the server, since it says who can be hidden.
drop policy if exists "anyone reads the clubs" on clubs;
create policy "anyone reads the clubs" on clubs for select to anon, authenticated using (true);
drop policy if exists "anyone reads the players" on players;
create policy "anyone reads the players" on players for select to anon, authenticated using (true);
drop policy if exists "anyone reads the squads" on squad_entries;
create policy "anyone reads the squads" on squad_entries for select to anon, authenticated using (true);

revoke all on clubs, players, squad_entries from anon, authenticated;
grant select (id, name, short_name, tla) on clubs to anon, authenticated;
grant select (id, name, date_of_birth, nationality) on players to anon, authenticated;
grant select (player_id, club_id, season_id, league_id, position, spot, shirt_number, display_name, valid_from, valid_to)
    on squad_entries to anon, authenticated;

-- Who plays where today, for the search. The age comes from the date of birth, on Romania's calendar.
-- security_invoker: whoever asks needs the rights above, so the view shows nothing they could not read anyway.
create or replace view current_squads with (security_invoker = true) as
select e.season_id,
       e.league_id,
       e.club_id,
       c.short_name as club,
       e.player_id,
       e.display_name as name,
       e.position,
       e.spot,
       e.shirt_number,
       p.nationality,
       extract(year from age(daily_date(), p.date_of_birth))::integer as age
from squad_entries e
join players p on p.id = e.player_id
join clubs c on c.id = e.club_id
where e.valid_to is null;

revoke all on current_squads from anon, authenticated;
grant select on current_squads to anon, authenticated;

-- The rows of a load, as update_squads() receives them from scripts/load_squads.py.
-- "position" is quoted: a keyword can name a table column, but not a column of returns table.
create or replace function squad_rows(p_entries jsonb)
returns table (
    player_id integer, club_id integer, league_id text, "position" text, spot text,
    shirt_number smallint, tier smallint, level text, display_name text
)
language sql
as $$
    select * from jsonb_to_recordset(p_entries) as e (
        player_id integer, club_id integer, league_id text, position text, spot text,
        shirt_number smallint, tier smallint, level text, display_name text
    );
$$;

-- One load = the squads of the whole season as the sources show them on p_day, all five leagues at once:
-- a move between two leagues is then a transfer, not a player who left plus a new one.
create or replace function update_squads(p_season_id text, p_entries jsonb, p_day date default daily_date())
returns table (opened integer, changed integer, closed integer)
language plpgsql
as $$
declare
    v_player integer;
    v_club integer;
begin
    -- Three checks refuse a broken load before anything changes.
    -- One row per player: twice is two clubs at once, or one club with a shirt number picked at random.
    select e.player_id into v_player from squad_rows(p_entries) e group by e.player_id having count(*) > 1 limit 1;
    if found then
        raise exception 'update_squads: player % is twice in the load', v_player;
    end if;

    -- History only moves forward: an earlier day would close or reopen rows behind later changes.
    if exists (
        select 1 from squad_entries s where s.season_id = p_season_id and greatest(s.valid_from, s.valid_to) > p_day
    ) then
        raise exception 'update_squads: % is before the last change of %', p_day, p_season_id;
    end if;

    -- A club never empties within a season: nobody from it means part of the load is missing (a league, a squad the
    -- source sent empty), and its whole squad would be closed by mistake.
    select s.club_id into v_club
    from squad_entries s
    where s.season_id = p_season_id
      and s.valid_to is null
      and not exists (select 1 from squad_rows(p_entries) e where e.club_id = s.club_id)
    limit 1;
    if found then
        raise exception 'update_squads: club % has nobody in the load of %', v_club, p_season_id;
    end if;

    -- Left the club: gone from its squad, whether he moved or left the five leagues.
    update squad_entries s
    set valid_to = p_day
    where s.season_id = p_season_id
      and s.valid_to is null
      and not exists (
          select 1 from squad_rows(p_entries) e where e.player_id = s.player_id and e.club_id = s.club_id
      );
    get diagnostics closed = row_count;

    -- Same club, something else changed (number, position, level...): the row is corrected in place.
    update squad_entries s
    set league_id = e.league_id,
        position = e.position,
        spot = e.spot,
        shirt_number = e.shirt_number,
        tier = e.tier,
        level = e.level,
        display_name = e.display_name
    from squad_rows(p_entries) e
    where s.season_id = p_season_id
      and s.valid_to is null
      and s.player_id = e.player_id
      and s.club_id = e.club_id
      and (s.league_id, s.position, s.spot, s.shirt_number, s.tier, s.level, s.display_name)
          is distinct from (e.league_id, e.position, e.spot, e.shirt_number, e.tier, e.level, e.display_name);
    get diagnostics changed = row_count;

    -- Joined the club: a new row. Back at a club he left earlier in the same season: his old row opens again
    -- from p_day, since the key allows one row per player, club and season.
    insert into squad_entries as s
        (player_id, club_id, season_id, league_id, position, spot, shirt_number, tier, level, display_name, valid_from)
    select e.player_id, e.club_id, p_season_id, e.league_id, e.position, e.spot, e.shirt_number, e.tier, e.level,
           e.display_name, p_day
    from squad_rows(p_entries) e
    where not exists (
        select 1
        from squad_entries o
        where o.player_id = e.player_id and o.club_id = e.club_id and o.season_id = p_season_id and o.valid_to is null
    )
    on conflict (player_id, club_id, season_id) do update
    set league_id = excluded.league_id,
        position = excluded.position,
        spot = excluded.spot,
        shirt_number = excluded.shirt_number,
        tier = excluded.tier,
        level = excluded.level,
        display_name = excluded.display_name,
        valid_from = excluded.valid_from,
        valid_to = null;
    get diagnostics opened = row_count;

    return next;
end;
$$;

-- Only the database owner loads squads (the scripts); the browser may not even call these.
revoke all on function squad_rows from public, anon, authenticated;
revoke all on function update_squads from public, anon, authenticated;
