-- One row per round: a logged-in player's, or a visitor's round played on the server (rounds.sql).
-- Runs after schema.sql and reference_data.sql.
-- Safe to run again.

-- A round is saved when it starts, so leaving the page cannot hide a loss: a round never finished counts as lost.
create table if not exists game_results (
    id               uuid        primary key default gen_random_uuid(),
    user_id          uuid        not null default auth.uid() references auth.users (id) on delete cascade, -- deleting an account deletes its rounds
    league_id        text        not null references leagues (id),
    season_id        text        not null references seasons (id),
    difficulty       text        not null check (difficulty in ('easy', 'medium', 'hard')),
    max_guesses      smallint    not null check (max_guesses between 1 and 10),
    started_at       timestamptz not null default now(),
    -- Written once, by the round played on the server (rounds.sql).
    finished_at      timestamptz,
    guesses          smallint,
    hints_used       smallint    check (hints_used between 0 and 3), -- three hints: the second clue, the team, the age
    won              boolean,
    target_player_id integer,    -- football-data.org ID, unknown for 2024-25; no foreign key while players is empty
    round_code       text,       -- encodeRound(), opened by result.html?r=
    -- The rule of roundPoints() in round.js; tests/points_cases.json keeps the two in step.
    points           integer     generated always as (
        case when won then 5
            * case difficulty when 'easy' then 1 when 'medium' then 2 when 'hard' then 4 end
            * greatest(2, 2 * (max_guesses + 1 - guesses) - hints_used)
        else 0 end
    ) stored,
    check (finished_at >= started_at),
    -- Only what encodeRound() writes (letters, digits, - and _), because the profile puts it in links.
    -- Real codes stay under 1,500 characters.
    check (round_code ~ '^[A-Za-z0-9_-]+$' and length(round_code) <= 4000)
    -- The checks on the guesses and the result come below: they changed with the round played on the server.
);

-- The second clue became a third hint on 29 Nov 2026 (HINTS in engine.js). A table made before that keeps its old
-- limit of two, because "create table if not exists" does not touch it: the check is replaced on every run.
alter table game_results drop constraint if exists game_results_hints_used_check;
alter table game_results add constraint game_results_hints_used_check check (hints_used between 0 and 3);

-- A hint costs half a step since 29 Nov 2026 (it cost a whole one before). A table made earlier keeps its old formula,
-- because "create table if not exists" does not touch it, so the formula is set on every run; Postgres then works out
-- the points of every saved round again, old ones included (Bogdan's choice). Needs Postgres 17.
alter table game_results alter column points set expression as (
    case when won then 5
        * case difficulty when 'easy' then 1 when 'medium' then 2 when 'hard' then 4 end
        * greatest(2, 2 * (max_guesses + 1 - guesses) - hints_used)
    else 0 end
);

-- The game's attempt limit (MAX_ATTEMPTS in engine.js), set by the database, not by the browser.
-- Applied on every run: changing it here changes new rounds only; old ones keep the limit they were played with.
alter table game_results alter column max_guesses set default 6;

-- The day, for a round of the day (daily_players.sql); null for every other round.
alter table game_results add column if not exists daily_on date references daily_players (day);

-- A round played on the server (rounds.sql): the database chose the hidden player and checked every guess, and it
-- ends the round when the minute runs out. A visitor's round there has no owner.
alter table game_results add column if not exists verified boolean not null default false;
alter table game_results add column if not exists timed_out boolean not null default false;
alter table game_results alter column user_id drop not null;

-- The checks on the guesses and the result, written again on every run. The first ones had no names, so they are
-- found by what they check: every check that mentions the guesses.
do $$
declare
    c record;
begin
    for c in
        select conname
        from pg_constraint
        where conrelid = 'game_results'::regclass and contype = 'c' and pg_get_constraintdef(oid) ~ '\mguesses\M'
    loop
        execute format('alter table game_results drop constraint %I', c.conname);
    end loop;
end
$$;

-- No guess at all only when the minute ran out first.
alter table game_results add constraint game_results_guesses_check
    check (guesses between 0 and max_guesses and (guesses > 0 or timed_out));
-- Lost after the last guess, or when the minute ran out.
alter table game_results add constraint game_results_lost_check check (won or guesses = max_guesses or timed_out);
-- In progress: no result yet. Finished: the whole result; a round finished by the browser also brings its code.
alter table game_results add constraint game_results_state_check check (
    (finished_at is null and not timed_out and num_nonnulls(guesses, hints_used, won, target_player_id, round_code) = 0)
    or (finished_at is not null and num_nulls(guesses, hints_used, won) = 0 and (verified or round_code is not null))
);
alter table game_results drop constraint if exists game_results_timed_out_check;
alter table game_results add constraint game_results_timed_out_check check (not timed_out or (verified and not won));

-- One round of the day per player, whatever the page does. Other rounds are not limited: their day is null,
-- and two nulls never count as equal.
create unique index if not exists game_results_one_round_a_day on game_results (user_id, daily_on);

create index if not exists game_results_user_started on game_results (user_id, started_at); -- the profile reads one player's rounds in order

-- The browser's own door is closed (29 Nov 2026): it could write any result, so any number of points. Rounds now start
-- and end only through the functions of rounds.sql. A function removed from this file would stay in the database,
-- so it is dropped here; its rounds stay in the history, marked as not verified.
drop function if exists finish_round(uuid, integer, integer, boolean, integer, text);
drop function if exists daily_round_open(date, timestamptz);

-- Rows: each player sees only their own rounds. No insert, update or delete policy: the history cannot be written or
-- rewritten from a browser.
alter table game_results enable row level security;

drop policy if exists "read own rounds" on game_results;
create policy "read own rounds" on game_results for select to authenticated
    using (user_id = (select auth.uid())); -- in a sub-select it is worked out once per query, not once per row

drop policy if exists "start own rounds" on game_results;

-- Supabase gives the browser roles every right by default; reading is all they keep.
revoke all on game_results from anon, authenticated;
grant select on game_results to authenticated;
