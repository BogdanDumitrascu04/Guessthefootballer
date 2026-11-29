// Loading and drawing shared by the game and the result page, so a guess looks the same on both.
const ROOT = '../../';
const ATTRIBUTES = [
    { key: 'team' },
    { key: 'position' },
    { key: 'age', numeric: true },
    { key: 'number', numeric: true },
    { key: 'nationality' },
];

// Data changes when a season is rebuilt, so the browser must check for a newer copy instead of reusing its cache.
async function getJson(path) {
    const response = await fetch(`${ROOT}${path}`, { cache: 'no-cache' });
    if (!response.ok) throw new Error(`${path}: ${response.status}`);
    return response.json();
}

function showLeagueMark(leagueId) {
    const mark = leagueMarks.create(leagueId);
    document.getElementById('leagueMark').replaceChildren(...(mark ? [mark] : []));
    leagueMarks.paint(document.documentElement, leagueId);
}

// The only switch for portraits: the clubs that agreed in writing to show their players. Empty: initials everywhere.
const PORTRAIT_CLUBS = [];

function hasPortrait(player) {
    return PORTRAIT_CLUBS.includes(player.team) && isOwnPortrait(player.photo);
}

// Namesakes in one league carry their club: "Raúl (Osasuna)".
function initialsOf(name) {
    const letters = name.replace(/\(.*\)/, '').split(' ').filter(Boolean).map(word => word[0]);
    return (letters.length > 1 ? letters[0] + letters.at(-1) : letters[0] ?? '?').toUpperCase();
}

function createAvatar(player, hidden = false) {
    if (!hidden && hasPortrait(player)) {
        const img = document.createElement('img');
        img.className = 'avatar';
        img.src = `${ROOT}${player.photo}`;
        img.alt = '';
        return img;
    }
    const initials = document.createElement('span');
    initials.className = 'avatar';
    initials.setAttribute('aria-hidden', 'true'); // the name is read out right after
    initials.textContent = hidden ? '?' : initialsOf(player.name);
    const colors = hidden ? null : clubBadges.themeOf(player.team);
    if (colors) {
        initials.classList.add('in-club-colours');
        for (const name of ['field', 'trim', 'ink']) initials.style.setProperty(`--${name}`, colors[name]);
    }
    return initials;
}

function createTeamLogo(team, className) {
    const badge = clubBadges.create(team);
    if (!badge) return document.createTextNode('');
    badge.classList.add(className);
    return badge;
}

function fillPlainReveal(card, player) {
    card.classList.add('reveal-plain');
    const name = document.createElement('div');
    name.className = 'reveal-name';
    name.textContent = player.name;
    const details = document.createElement('div');
    details.className = 'reveal-details';
    details.textContent = [player.team, shownValue('position', player.position), player.number != null ? `#${player.number}` : null].filter(Boolean).join(' · ');
    card.replaceChildren(createTeamLogo(player.team, 'reveal-badge'), name, details);
}

// The hidden player as his ticket from the album. Old seasons and players who have moved have none: there, the club's badge.
function createReveal(player, { season, win, lost = false, compact = false }) {
    const card = document.createElement('div');
    card.className = 'reveal';
    import('./album/reveal.js')
        .then(album => album.createRevealTicket(player, season, { win, lost, compact }))
        .catch(error => console.warn('Ticket not shown:', error.message))
        .then(ticket => (ticket ? card.replaceChildren(ticket) : fillPlainReveal(card, player)));
    return card;
}

// hidden: the result page keeps the answer's name back until the viewer asks for it.
// tiles: the database's verdicts in a round played on the server (sql/rounds.sql); without them they come from target.
function createAttempt(player, number, { target, tiles, fresh = false, hidden = false }) {
    const row = document.createElement('div');
    row.className = fresh ? 'attempt fresh' : 'attempt';

    const who = document.createElement('div');
    who.className = 'attempt-player';
    const position = document.createElement('span');
    position.className = 'attempt-number';
    position.textContent = `${number}.`;
    const name = document.createElement('span');
    name.textContent = hidden ? '???' : player.name;
    who.append(position, createAvatar(player, hidden), name);
    row.appendChild(who);

    ATTRIBUTES.forEach((attribute, i) => {
        const tile = createTile(player, attribute, target, hidden, tiles?.[attribute.key]);
        tile.style.setProperty('--i', i);
        row.appendChild(tile);
    });
    return row;
}

// Countries are compared by code, because the same one can have two names in the data ("Congo DR", "DR Congo").
function compared(player, key) {
    return key === 'nationality' ? COUNTRY_CODES[player[key]] ?? player[key] : player[key];
}

function isMatch(player, target, key) {
    return player[key] != null && compared(player, key) === compared(target, key);
}

const POSITIONS = ['goalkeeper', 'defender', 'midfielder', 'forward'];

// A value the dictionaries do not know (an edited link) is shown as it came.
function shownValue(key, value) {
    if (key === 'nationality' && Object.hasOwn(COUNTRY_CODES, value)) return clueCountry(COUNTRY_CODES[value]);
    const position = key === 'position' && String(value).toLowerCase();
    if (!POSITIONS.includes(position)) return value;
    const text = t(`pos_${position}`);
    return text[0].toUpperCase() + text.slice(1);
}

// What a guess says about one attribute: match; for the numbers, up or down towards the hidden value; otherwise miss.
function verdictOf(player, target, key, numeric) {
    if (isMatch(player, target, key)) return 'match';
    if (numeric && target[key] != null) return player[key] < target[key] ? 'up' : 'down';
    return 'miss';
}

// hidden: the winning row's values (club, age, number...) would give the name away, so only the ticks show.
// verdict: given by the database in a round played on the server; null when the guessed value is unknown.
function createTile(player, { key, numeric }, target, hidden = false, verdict = verdictOf(player, target, key, numeric)) {
    const tile = document.createElement('div');
    tile.className = `tile tile-${key}`;
    const label = document.createElement('span');
    label.className = 'tile-label';
    label.textContent = t(key);
    const body = document.createElement('span');
    body.className = 'tile-body';
    if (key === 'team' && !hidden) body.appendChild(createTeamLogo(player.team, 'tile-logo'));

    const value = document.createElement('span');
    value.className = 'tile-value';
    const guessed = player[key];
    if (guessed == null || verdict == null) {
        value.textContent = '—';
    } else if (hidden) {
        tile.classList.add('match');
        value.textContent = '✓';
    } else if (verdict === 'match') {
        tile.classList.add('match');
        value.textContent = `${shownValue(key, guessed)} ✓`;
    } else if (verdict === 'up' || verdict === 'down') {
        value.textContent = `${guessed} ${verdict === 'up' ? '↑' : '↓'}`;
    } else {
        value.textContent = shownValue(key, guessed);
    }
    body.appendChild(value);
    tile.append(label, body);
    return tile;
}

// The clues: the game and the result page write the same sentence from the same facts (data/.../clues, build_clues.py).
const CLUE_WHEN = { summer: 'whenSummer', winter: 'whenWinter', year: 'whenYear' };

function clueMoney([min, max]) {
    if (!min) return t('moneyUnder', { max });
    if (max == null) return t('moneyOver', { min });
    return t('moneyRange', { min, max });
}

function clueCountry(code) {
    const own = t(`nation_${code}`); // England, Scotland... are not countries to the browser, and some names are too long
    if (own !== `nation_${code}`) return own;
    try {
        return new Intl.DisplayNames([currentLanguage], { type: 'region' }).of(code);
    } catch {
        return code;
    }
}

function clueHeight(cm) {
    return `${(cm / 100).toLocaleString(currentLanguage, { minimumFractionDigits: 2 })} m`;
}

// "7 goals", "1 gol", "20 de goluri": the browser knows each language's plural forms.
function counted(word, n) {
    const rule = new Intl.PluralRules(currentLanguage).select(n);
    const key = `n_${word}_${rule}`;
    const text = t(key, { n });
    return text === key ? t(`n_${word}_other`, { n }) : text;
}

function ordinal(n) {
    if (currentLanguage === 'en') {
        const suffix = { one: 'st', two: 'nd', few: 'rd' }[new Intl.PluralRules('en', { type: 'ordinal' }).select(n)] ?? 'th';
        return `${n}${suffix}`;
    }
    if (currentLanguage === 'fr') return n === 1 ? '1er' : `${n}e`;
    if (currentLanguage === 'es') return `${n}.º`;
    return String(n);
}

function cluePlace(c) {
    return t(c.tie ? 'placeTie' : 'place', { n: ordinal(c.rank) });
}

// Top-5 league names are the same everywhere; another league reads better as a country ("a Belgian club").
function clueLeague(name) {
    const key = `league_${name}`;
    const own = t(key);
    return own === key ? name : own;
}

function clueWhen(c) {
    return c.year ? t(CLUE_WHEN[c.window] || 'whenYear', { year: c.year }) : '';
}

function clueList(names) {
    return new Intl.ListFormat(currentLanguage, { type: 'conjunction' }).format(names);
}

// How a player arrived. Older links carry the first version of this fact (league, window, fee): it reads the same way.
function clueMove(c) {
    const when = clueWhen(c);
    const fee = c.fee ? t('forFee', { fee: clueMoney(c.fee) }) : '';
    const free = c.free ? t('forFree') : '';
    const league = c.league && clueLeague(c.league);
    if (c.rival === 'rival') return t('moveRival', { when });
    if (c.rival === 'city') return c.free ? t('moveCityRival', { when }) + free : t('moveFromCityRival', { when }) + fee;
    if (c.to || c.into) {
        if (!league) return t('moveInto', { into: clueLeague(c.into), when });
        return t('moveBetween', { league, to: clueLeague(c.to || c.into), when }) + fee;
    }
    if (c.changed) return t('moveChanged', { when });
    if (c.outside === 'europe') return t('moveOutsideEurope', { when });
    if (c.outside) return t('moveOutside', { when }) + fee;
    if (c.from) return t(when ? 'moveFrom' : 'moveFromAny', { club: c.from, when }) + fee + free;
    if (league) return t(when ? (c.same ? 'moveSameLeague' : 'moveLeague') : 'moveLeagueAny', { league, when }) + fee + free;
    if (c.fee) return t(when ? 'moveFee' : 'moveFeeAny', { fee: clueMoney(c.fee), when });
    return t('moveWhen', { when });
}

function clueTrophies(c) {
    if (c.n === 1) {
        if (c.club && c.year) return t('clueUclWinWith', { club: c.club, year: c.year });
        return c.year ? t('clueUclWinYear', { year: c.year }) : t('clueUclWin');
    }
    const years = c.years ? t('clueUclYears', { years: c.years.join(', ') }) : '';
    const clubs = c.clubs ? t('clueUclClubs', { n: c.clubs }) : '';
    return t('clueUclWins', { times: counted('times', c.n) }) + years + clubs;
}

const MOMENTS = { finalWinner: 'momentFinalWinner', finalTwice: 'momentFinalTwice', finalGoal: 'momentFinalGoal',
    finalAssist: 'momentFinalAssist', semiWinner: 'momentSemiWinner' };

const CLUE_TEXT = {
    position: c => t(`pos_${c.detail}`),
    goals: c => {
        if (c.rank) return t('clueGoalsRank', { place: cluePlace(c), league: c.league, goals: counted('goals', c.n) });
        const games = c.games ? t('clueInGames', { games: counted('games', c.games) }) : '';
        return t('clueGoals', { goals: counted('goals', c.n), league: c.league }) + games;
    },
    assists: c => (c.rank
        ? t('clueAssistsRank', { place: cluePlace(c), league: c.league, n: c.n })
        : t('clueAssists', { assists: counted('assists', c.n), league: c.league })),
    goalsAssists: c => t('clueGoalsAssists', { goals: counted('goals', c.goals), assists: counted('assists', c.assists), league: c.league }),
    defenderGoals: c => (c.rank === 1 && !c.tie
        ? t('clueDefenderTop', { league: c.league, n: c.n })
        : t('clueDefenderRank', { place: cluePlace(c), league: c.league, n: c.n })),
    yellows: c => t('clueYellows', { place: cluePlace(c), league: c.league, n: c.n }),
    reds: c => t('clueReds', { reds: counted('reds', c.n), league: c.league }),
    allGames: c => t('clueAllGames', { league: c.league }),
    games: c => t('clueGames', { games: counted('games', c.n), league: c.league }),
    noYellows: c => t('clueNoYellows', { games: counted('games', c.games), league: c.league }),
    uclWins: clueTrophies,
    worldCup: c => t('clueWorldCup', c),
    ballonDor: c => t('clueBallonDor', c),
    cleanSheets: c => t('clueCleanSheets', c),
    moment: c => t(MOMENTS[c.what] ?? 'momentFinalGoal', { cup: t(`cupOf_${c.cup}`), year: c.year, against: c.against }),
    playedFor: c => t(c.also ? 'clueBigClubsAlso' : 'clueBigClubs', { clubs: clueList(c.clubs) }),
    academy: c => t('clueAcademy', c),
    transfer: clueMove,
    promoted: c => t('cluePromoted', c),
    debut: c => t('clueDebut', { league: c.league, age: counted('age', c.age) }),
    leagues: c => t('clueLeagues', c),
    alsoLeague: c => t('clueAlsoLeague', { league: c.league }),
    born: c => t('clueBornIn', { country: clueCountry(c.country) }),
    bornYear: c => t('clueBornYear', c),
    height: c => t('clueHeightOnly', { height: clueHeight(c.cm) }),
    foot: c => t(`clueFoot_${c.foot}`),
    footHeight: c => `${t(`clueFoot_${c.foot}`)}, ${t('clueHeightOnly', { height: clueHeight(c.cm) })}`,
    peakOver: c => t('cluePeakOver', c),
    uclGames: c => t('clueUclGames', { games: counted('games', c.n) }),
    uclPlayed: () => t('clueUclPlayed'),
    oneClub: c => t(c.pro ? 'clueOneClubPro' : 'clueOneClub'),
    family: c => t(`family_${c.relation}`, c),
    contract: c => t('clueUntil', c),
    // The first clues, still in links shared before 29 Nov 2026.
    season: c => t('clueSeason', c),
    caps: c => t('clueCaps', c),
    peak: c => t('cluePeak', { value: clueMoney(c.value) }),
    body: c => [c.foot && t('clueFoot', { foot: t(`foot_${c.foot}`) }), c.height && t('clueHeight', { height: clueHeight(c.height) })]
        .filter(Boolean).join(' · '),
};

// A clue is a list of facts ("Fundaș central, 1,94 m"); an old link has a single fact instead.
function describeClue(clue) {
    const facts = Array.isArray(clue) ? clue : clue ? [clue] : [];
    const text = facts.map(f => CLUE_TEXT[f?.type]?.(f)).filter(Boolean).join(', ');
    return text ? text[0].toUpperCase() + text.slice(1) : null;
}

// Stars are recognised by their careers, lesser-known players by curiosities (Bogdan's choice, 23 Nov 2026).
function clueTitle(difficulty) {
    return t(difficulty === 'hard' ? 'clueTrivia' : 'clueScout');
}

// The first clue is free; the second shows once its hint is opened.
function createClueCard(clues, difficulty, { more = false } = {}) {
    const [first, second] = clues ?? [];
    const text = describeClue(first);
    if (!text) return null;
    const card = document.createElement('section');
    card.className = 'clue-card';
    const title = document.createElement('span');
    title.className = 'clue-title';
    title.textContent = `💡 ${clueTitle(difficulty)}`;
    const body = document.createElement('p');
    body.className = 'clue-text';
    body.textContent = text; // a clue can come from a link anyone can edit: text only, never HTML
    card.append(title, body);
    const extra = more && describeClue(second);
    if (extra) {
        const line = document.createElement('p');
        line.className = 'clue-text clue-second';
        line.textContent = extra;
        card.append(line);
    }
    return card;
}
