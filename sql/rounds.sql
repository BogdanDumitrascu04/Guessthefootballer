-- The round played on the server: the database picks the hidden player, checks every guess and ends the round, so the
-- browser learns who it was only at the end. Visitors play the same way, for nothing: their rounds have no owner and
-- are deleted a day later. Runs after daily_rounds.sql and squads.sql. Safe to run again.
-- The browser's own rounds (insert + finish_round(), start_daily_round()) stay until the site moves to these functions.

-- What only the database knows during a round: the hidden player as he was when it started (a transfer loaded meanwhile
-- does not change the answer), and what was tried. No policy and no rights: the functions below are the only door.
create table if not exists round_secrets (
    round_id     uuid        primary key references game_results (id) on delete cascade,
    player_id    integer     not null references players (id),
    club_id      integer     not null references clubs (id),
    position     text,
    age          smallint,
    shirt_number smallint,
    country      text,
    ends_at      timestamptz not null,           -- 90 seconds after the start (one minute until Bogdan's iPhone test, 29 Nov 2026), on the database's clock
    attempts     jsonb       not null default '[]', -- one object per guess: the player and his tiles
    hints        text[]      not null default '{}'  -- the hints opened, in order
);

alter table round_secrets enable row level security;
revoke all on round_secrets from anon, authenticated;

-- When each hint opens, as HINTS in engine.js: the second clue after 1 guess, the team after 2, the age after 4.
create or replace function hint_after(p_hint text) returns integer
language sql
immutable
as $$
    select case p_hint when 'more' then 1 when 'team' then 2 when 'age' then 4 end;
$$;

-- The round as the browser may see it: the hidden player and the points only once it is over.
create or replace function round_view(p_round_id uuid) returns jsonb
language sql
as $$
    select jsonb_build_object(
        'round_id', r.id,
        'league_id', r.league_id,
        'season_id', r.season_id,
        'difficulty', r.difficulty,
        'daily_on', r.daily_on,
        'max_guesses', r.max_guesses,
        'seconds_left', case when r.finished_at is null
            then greatest(0, ceil(extract(epoch from s.ends_at - now())))::integer else 0 end,
        'clue', coalesce(c.clues -> 0, '[]'),
        'clue_count', coalesce(jsonb_array_length(c.clues), 0), -- whether a second clue exists, not what it says
        'attempts', s.attempts,
        'hints', '{}'::jsonb
            || case when 'more' = any(s.hints) then jsonb_build_object('more', coalesce(c.clues -> 1, '[]')) else '{}' end
            || case when 'team' = any(s.hints) then jsonb_build_object('team', (
                   select jsonb_build_object('club_id', k.id, 'club', k.short_name) from clubs k where k.id = s.club_id
               )) else '{}' end
            || case when 'age' = any(s.hints) then jsonb_build_object('age', s.age) else '{}' end,
        'finished', r.finished_at is not null,
        'won', r.won,
        'timed_out', r.timed_out,
        'player_id', r.target_player_id, -- written only when the round ends
        'points', case when r.finished_at is not null then r.points end,
        'clues', case when r.finished_at is not null then coalesce(c.clues, '[]') end -- both, for the result page
    )
    from game_results r
    join round_secrets s on s.round_id = r.id
    left join player_clues c on c.player_id = s.player_id and c.season_id = r.season_id
    where r.id = p_round_id;
$$;

-- A round whose time is over is lost, closed at the moment the time ran out, by whichever call comes first.
create or replace function close_if_late(p_round_id uuid) returns void
language sql
as $$
    update game_results r
    set finished_at = s.ends_at,
        guesses = jsonb_array_length(s.attempts),
        hints_used = cardinality(s.hints),
        won = false,
        timed_out = true,
        target_player_id = s.player_id
    from round_secrets s
    where r.id = p_round_id and s.round_id = r.id and r.finished_at is null and s.ends_at <= now();
$$;

-- Hides a player for a round: his club now, or his last one if he has left the five leagues (a player of the day).
-- Returns who was hidden; null if the player has no squad in the season.
create or replace function hide_player(p_round_id uuid, p_player_id integer, p_season_id text) returns integer
language sql
as $$
    insert into round_secrets (round_id, player_id, club_id, position, age, shirt_number, country, ends_at)
    select p_round_id, e.player_id, e.club_id, e.position, extract(year from age(daily_date(), p.date_of_birth)),
           e.shirt_number, p.country, now() + interval '90 seconds'
    from squad_entries e
    join players p on p.id = e.player_id
    where e.player_id = p_player_id and e.season_id = p_season_id
    order by e.valid_to is null desc, e.valid_from desc
    limit 1
    returning player_id;
$$;

-- Starts a round: a random player of the league and the level, among those at a club today.
-- Security definer, like every function below: the browser has no right on the tables it writes.
create or replace function start_round(p_league_id text, p_season_id text, p_difficulty text) returns jsonb
language plpgsql
security definer
set search_path from current
as $$
declare
    v_player integer;
    v_round uuid;
begin
    -- A visitor's rounds count for nothing, and nobody comes back to them a day later.
    delete from game_results where user_id is null and started_at < now() - interval '1 day';

    select e.player_id into v_player
    from squad_entries e
    where e.league_id = p_league_id and e.season_id = p_season_id and e.valid_to is null and e.level = p_difficulty
    order by random()
    limit 1;
    if v_player is null then
        raise exception 'start_round: nobody to hide in % % (%)', p_league_id, p_season_id, p_difficulty;
    end if;

    insert into game_results (user_id, league_id, season_id, difficulty, verified)
    values (auth.uid(), p_league_id, p_season_id, p_difficulty, true)
    returning id into v_round;
    perform hide_player(v_round, v_player, p_season_id);
    return round_view(v_round);
end;
$$;

-- The round of the day: the calendar's player, an Easy round. A logged-in player gets back the round he already started
-- (one a day: game_results_one_round_a_day); a visitor starts a new one each time, for nothing.
create or replace function start_day_round() returns jsonb
language plpgsql
security definer
set search_path from current
as $$
declare
    v_day daily_players;
    v_round uuid;
begin
    select * into v_day from daily_players where day = daily_date();
    if not found then
        raise exception 'start_day_round: no player today';
    end if;

    if auth.uid() is not null then
        select id into v_round from game_results where user_id = auth.uid() and daily_on = v_day.day;
        if v_round is not null and not exists (select 1 from round_secrets where round_id = v_round) then
            raise exception 'start_day_round: today''s round was started in the browser''s game';
        end if;
    end if;

    if v_round is null then
        delete from game_results where user_id is null and started_at < now() - interval '1 day';
        insert into game_results (user_id, daily_on, league_id, season_id, difficulty, verified)
        values (auth.uid(), v_day.day, v_day.league_id, v_day.season_id, 'easy', true)
        returning id into v_round;
        if hide_player(v_round, v_day.player_id, v_day.season_id) is null then
            raise exception 'start_day_round: today''s player has no squad in %', v_day.season_id;
        end if;
    end if;

    perform close_if_late(v_round);
    return round_view(v_round);
end;
$$;

-- A guess, by the player's ID: the answer is only the tiles. The 6th wrong guess, or the right one, ends the round.
-- A guess after the end (the time ran out) does not count: the round comes back as it ended.
create or replace function guess_player(p_round_id uuid, p_player_id integer) returns jsonb
language plpgsql
security definer
set search_path from current
as $$
declare
    v_round game_results;
    v_secret round_secrets;
    v_tiles jsonb;
    v_guesses integer;
begin
    select * into v_round
    from game_results
    where id = p_round_id and verified and user_id is not distinct from auth.uid(); -- a visitor's: whoever has its ID
    if not found then
        raise exception 'guess_player: no such round for this player';
    end if;

    perform close_if_late(p_round_id);
    -- Locked: two guesses sent at once are counted one after the other.
    select * into v_secret from round_secrets where round_id = p_round_id for update;
    if exists (select 1 from game_results where id = p_round_id and finished_at is not null) then
        return round_view(p_round_id);
    end if;
    if v_secret.attempts @> jsonb_build_array(jsonb_build_object('player_id', p_player_id)) then
        raise exception 'guess_player: % was already tried', p_player_id;
    end if;

    -- One tile per attribute, as createTile() in common.js: match; for age and number an arrow towards the hidden value
    -- (up: his is higher); otherwise miss. Null when the guessed player's value is unknown.
    select jsonb_build_object(
        'player_id', e.player_id,
        'team', case when e.club_id = v_secret.club_id then 'match' else 'miss' end,
        'position', case when e.position is null then null
                         when e.position = v_secret.position then 'match' else 'miss' end,
        'age', case when g.age is null then null
                    when g.age = v_secret.age then 'match'
                    when v_secret.age is null then 'miss'
                    when g.age < v_secret.age then 'up' else 'down' end,
        'number', case when e.shirt_number is null then null
                       when e.shirt_number = v_secret.shirt_number then 'match'
                       when v_secret.shirt_number is null then 'miss'
                       when e.shirt_number < v_secret.shirt_number then 'up' else 'down' end,
        'nationality', case when p.country is null then null
                            when p.country = v_secret.country then 'match' else 'miss' end
    ) into v_tiles
    from squad_entries e
    join players p on p.id = e.player_id
    cross join lateral (select extract(year from age(daily_date(), p.date_of_birth))::integer as age) g
    where e.player_id = p_player_id and e.season_id = v_round.season_id
    order by e.valid_to is null desc, e.valid_from desc -- as in hide_player: the player of the day may have left
    limit 1;
    if v_tiles is null then
        raise exception 'guess_player: % has no squad in %', p_player_id, v_round.season_id;
    end if;

    update round_secrets
    set attempts = attempts || jsonb_build_array(v_tiles)
    where round_id = p_round_id
    returning jsonb_array_length(attempts) into v_guesses;

    if p_player_id = v_secret.player_id or v_guesses = v_round.max_guesses then
        update game_results
        set finished_at = now(),
            guesses = v_guesses,
            hints_used = cardinality(v_secret.hints),
            won = (p_player_id = v_secret.player_id),
            target_player_id = v_secret.player_id
        where id = p_round_id;
    end if;
    return round_view(p_round_id);
end;
$$;

-- Opens a hint once its guesses are made. Each hint costs half a step of the points (hints_used); opening it again
-- costs nothing more.
create or replace function open_hint(p_round_id uuid, p_hint text) returns jsonb
language plpgsql
security definer
set search_path from current
as $$
declare
    v_secret round_secrets;
begin
    if not exists (
        select 1 from game_results where id = p_round_id and verified and user_id is not distinct from auth.uid()
    ) then
        raise exception 'open_hint: no such round for this player';
    end if;

    perform close_if_late(p_round_id);
    select * into v_secret from round_secrets where round_id = p_round_id for update;
    if exists (select 1 from game_results where id = p_round_id and finished_at is not null) then
        return round_view(p_round_id);
    end if;
    if hint_after(p_hint) is null then
        raise exception 'open_hint: % is not a hint', p_hint;
    end if;
    if jsonb_array_length(v_secret.attempts) < hint_after(p_hint) then
        raise exception 'open_hint: % opens after % guesses', p_hint, hint_after(p_hint);
    end if;

    if not (p_hint = any(v_secret.hints)) then
        update round_secrets set hints = hints || p_hint where round_id = p_round_id;
    end if;
    return round_view(p_round_id);
end;
$$;

-- The round again, after a reload: still running, or how it ended.
create or replace function get_round(p_round_id uuid) returns jsonb
language plpgsql
security definer
set search_path from current
as $$
begin
    if not exists (
        select 1 from game_results where id = p_round_id and verified and user_id is not distinct from auth.uid()
    ) then
        raise exception 'get_round: no such round for this player';
    end if;
    perform close_if_late(p_round_id);
    return round_view(p_round_id);
end;
$$;

-- The code of the result page (encodeRound() in round.js), written by the browser once the round is over: the profile
-- opens it later. Once only, and only by the round's player.
create or replace function save_round_code(p_round_id uuid, p_code text) returns void
language plpgsql
security definer
set search_path from current
as $$
begin
    update game_results
    set round_code = p_code
    where id = p_round_id and verified and user_id = auth.uid() and finished_at is not null and round_code is null;
    if not found then
        raise exception 'save_round_code: no finished round without a code for this player';
    end if;
end;
$$;

-- The browser calls only these doors; the helpers inside them are closed to it.
revoke all on function round_view, close_if_late, hide_player from public, anon, authenticated;
revoke all on function start_round, start_day_round, guess_player, open_hint, get_round from public;
grant execute on function start_round, start_day_round, guess_player, open_hint, get_round to anon, authenticated;
revoke all on function save_round_code from public, anon;
grant execute on function save_round_code to authenticated;
