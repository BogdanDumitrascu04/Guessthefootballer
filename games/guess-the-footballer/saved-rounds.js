// What the player's account reads back (sql/game_results.sql): the rounds are written only by the server (rounds.sql).

// The game's league names, the football-data.org codes the database uses, and the names shown on the profile.
const LEAGUES = [
    { slug: 'premier-league', code: 'PL', name: 'Premier League' },
    { slug: 'la-liga', code: 'PD', name: 'La Liga' },
    { slug: 'bundesliga', code: 'BL1', name: 'Bundesliga' },
    { slug: 'serie-a', code: 'SA', name: 'Serie A' },
    { slug: 'ligue-1', code: 'FL1', name: 'Ligue 1' },
];

async function hasCard(playerId) {
    const { data, error } = await supabaseClient
        .from('user_cards')
        .select('player_id')
        .eq('user_id', currentUser.id)
        .eq('player_id', playerId)
        .maybeSingle();
    if (error) throw error;
    return Boolean(data);
}

const NO_STATS = { total_points: 0, rounds_played: 0, rounds_won: 0, win_percent: 0, current_streak: 0, best_streak: 0 };

// The player_stats view (sql/player_stats.sql) has no row for a player who has not played yet: that is all zeros.
async function loadPlayerStats() {
    const { data, error } = await supabaseClient
        .from('player_stats')
        .select(Object.keys(NO_STATS).join(', '))
        .eq('user_id', currentUser.id)
        .maybeSingle();
    if (error) throw error;
    return data ?? NO_STATS;
}

const NO_DAILY_STATS = { days_played: 0, days_won: 0, current_streak: 0, best_streak: 0 };

// The daily_stats view (sql/daily_rounds.sql) has no row for a player who has never played the round of the day.
async function loadDailyStats() {
    const { data, error } = await supabaseClient
        .from('daily_stats')
        .select(Object.keys(NO_DAILY_STATS).join(', '))
        .eq('user_id', currentUser.id)
        .maybeSingle();
    if (error) throw error;
    return data ?? NO_DAILY_STATS;
}

// Newest first. The policies already keep other players' rounds out; the filter lets the index do the work.
async function loadRoundHistory(limit = 100) {
    const { data, error } = await supabaseClient
        .from('game_results')
        .select('id, league_id, season_id, difficulty, max_guesses, started_at, finished_at, guesses, won, points, round_code, daily_on')
        .eq('user_id', currentUser.id)
        .order('started_at', { ascending: false })
        .limit(limit);
    if (error) throw error;
    return data;
}
