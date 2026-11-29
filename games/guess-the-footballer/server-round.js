// The round played on the server (sql/rounds.sql): the database hides the player, answers each guess with its tiles
// and ends the round, so this page learns who it was only at the end. Visitors play it too, without an account.
// Every call returns the round as the database sees it (round_view()). One name in the global space of the game's scripts.
const serverRound = (() => {
    const TIMEOUT = 8000; // ms; a paused database must not leave a guess waiting for ever

    async function call(name, args) {
        const { data, error } = await supabaseClient.rpc(name, args).abortSignal(AbortSignal.timeout?.(TIMEOUT));
        if (error) throw error;
        return data;
    }

    function codeOf(slug) {
        return LEAGUES.find(league => league.slug === slug)?.code;
    }

    return {
        start: (slug, season, difficulty) =>
            call('start_round', { p_league_id: codeOf(slug), p_season_id: season, p_difficulty: difficulty }),
        startDay: () => call('start_day_round', {}),
        guess: (roundId, playerId) => call('guess_player', { p_round_id: roundId, p_player_id: playerId }),
        hint: (roundId, key) => call('open_hint', { p_round_id: roundId, p_hint: key }),
        get: roundId => call('get_round', { p_round_id: roundId }),
        saveCode: (roundId, code) => call('save_round_code', { p_round_id: roundId, p_code: code }),
    };
})();
