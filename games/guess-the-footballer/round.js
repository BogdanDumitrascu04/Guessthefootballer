// A finished round as a short text that fits in a link. It keeps only what happened; whether the
// round was won, the colours and the points are worked out from it. Each player carries what was
// shown during the round, so a later transfer or birthday does not change an old round.
const ROUND_VERSION = 3; // bump when the format changes, and keep reading the old versions
const READABLE_VERSIONS = [1, 2, 3]; // 2 added the opening clue; 3 holds both clues, each a list of facts
const CLUE_TYPES = [
    'position', 'goals', 'assists', 'goalsAssists', 'defenderGoals', 'yellows', 'reds', 'allGames', 'games', 'noYellows',
    'uclWins', 'worldCup', 'ballonDor', 'cleanSheets', 'moment', 'playedFor', 'academy', 'transfer', 'promoted', 'debut',
    'leagues', 'alsoLeague', 'born', 'bornYear', 'height', 'foot', 'footHeight', 'peakOver', 'uclGames', 'uclPlayed',
    'oneClub', 'family', 'contract',
    'season', 'caps', 'peak', 'body', // the first clues, in version 2 links
];
const PLAYER_FIELDS = ['id', 'name', 'team', 'position', 'age', 'number', 'nationality', 'photo'];
const OWN_PORTRAIT = /^images\/portraits\/(?!.*\.\.)[\w./ -]+$/;

// Old links carry pictures from other sites or folders, and anyone can edit a link: only our own portraits are kept.
function isOwnPortrait(photo) {
    return typeof photo === 'string' && OWN_PORTRAIT.test(photo);
}

function snapshot(player) {
    const copy = Object.fromEntries(PLAYER_FIELDS.map(key => [key, player[key] ?? null]));
    if (!isOwnPortrait(copy.photo)) copy.photo = null;
    return copy;
}

function createRound({ league, season, difficulty, date, max, hints, target, guesses, clues = [] }) {
    const copy = snapshot(target);
    return {
        league,
        season,
        difficulty,
        date,
        max, // the attempt limit of that day: a later change of rules must not rewrite old rounds
        hints: [...hints],
        // Both clues travel with the round, so a friend sees what the player saw; the second only if it was opened.
        clues: clues.map(clue => clue.map(fact => ({ ...fact }))),
        target: copy,
        // The winning guess is the target itself, so it is stored once and compared by identity.
        guesses: guesses.map(p => (p === target ? copy : snapshot(p))),
    };
}

function isWon(round) {
    return round.guesses[round.guesses.length - 1] === round.target;
}

const POINT_STEP = 10;
const DIFFICULTY_MULTIPLIER = { easy: 1, medium: 2, hard: 4 };

// Points come from the round, never from the browser's word: every extra guess costs one step, every hint
// half a step (Bogdan, 29 Nov: a full step made a hard round won with hints worth too little), and a win is
// worth at least one step. Counted in half steps, so the database does the same sum in whole numbers.
function halfSteps(round) {
    return 2 * (round.max + 1 - round.guesses.length) - round.hints.length;
}

function roundPoints(round) {
    const multiplier = DIFFICULTY_MULTIPLIER[round.difficulty];
    if (!isWon(round) || !multiplier) return 0;
    return POINT_STEP / 2 * multiplier * Math.max(2, halfSteps(round));
}

// "120 − 1 × 40 − 2 × 20", so the points explain themselves; nothing when none were lost or the minimum applied.
function pointsSum(round) {
    const multiplier = DIFFICULTY_MULTIPLIER[round.difficulty];
    const guesses = round.guesses.length - 1;
    const hints = round.hints.length;
    if (!isWon(round) || !multiplier || !(guesses + hints) || halfSteps(round) <= 2) return null;
    const step = POINT_STEP * multiplier;
    const parts = [`${step * round.max}`];
    if (guesses) parts.push(`${guesses} × ${step}`);
    if (hints) parts.push(`${hints} × ${step / 2}`);
    return parts.join(' − ');
}

function packPlayer(player) {
    return PLAYER_FIELDS.map(key => player[key]);
}

function unpackPlayer(values) {
    return snapshot(Object.fromEntries(PLAYER_FIELDS.map((key, i) => [key, values[i]])));
}

// Base64url: links break on "+", "/" and "=".
function toBase64Url(text) {
    const bytes = new TextEncoder().encode(text);
    let binary = '';
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function fromBase64Url(code) {
    const binary = atob(code.replace(/-/g, '+').replace(/_/g, '/'));
    return new TextDecoder().decode(Uint8Array.from(binary, c => c.charCodeAt(0)));
}

function encodeRound(round) {
    // Positions instead of field names keep the link short; the target is player 0.
    const players = [round.target, ...round.guesses.filter(p => p !== round.target)];
    const order = round.guesses.map(p => players.indexOf(p));
    const packed = [
        ROUND_VERSION, round.league, round.season, round.difficulty, round.date, round.max, round.hints, players.map(packPlayer), order,
        round.clues,
    ];
    return toBase64Url(JSON.stringify(packed));
}

// A fact from a link is shown as text only; anything that is not a known type with plain values is dropped.
// Lists are short: a fee band, two or three clubs, the years of a title.
function cleanFact(fact) {
    if (!fact || typeof fact !== 'object' || Array.isArray(fact) || !CLUE_TYPES.includes(fact.type)) return null;
    const plain = value => value === null || ['string', 'number', 'boolean'].includes(typeof value);
    const ok = Object.values(fact).every(v => plain(v) || (Array.isArray(v) && v.length <= 3 && v.every(plain)));
    return ok ? fact : null;
}

function cleanClues(clues, version) {
    if (version < 3) return clues && cleanFact(clues) ? [[clues]] : []; // version 2: one fact, the opening clue
    if (!Array.isArray(clues)) return [];
    const out = [];
    for (const clue of clues.slice(0, 2)) {
        const facts = Array.isArray(clue) ? clue.slice(0, 3).map(cleanFact) : [];
        if (!facts.length || facts.includes(null)) break; // a second clue never stands without its first
        out.push(facts);
    }
    return out;
}

// Links are typed, cut and pasted by people, so anything unreadable gives null instead of an error.
function decodeRound(code) {
    try {
        const [version, league, season, difficulty, date, max, hints, players, order, clues] = JSON.parse(fromBase64Url(code));
        if (!READABLE_VERSIONS.includes(version) || !Array.isArray(players) || !players.length || !Array.isArray(order)) return null;
        if (!players.every(p => Array.isArray(p) && typeof p[1] === 'string' && p[1])) return null; // every player needs a name
        if (!Number.isInteger(max) || max < 1 || !Array.isArray(hints) || order.some(i => !Number.isInteger(i) || i < 0 || i >= players.length)) return null;
        const unpacked = players.map(unpackPlayer);
        const shown = version >= 2 ? cleanClues(clues, version) : [];
        return { league, season, difficulty, date, max, hints, clues: shown, target: unpacked[0], guesses: order.map(i => unpacked[i]) };
    } catch {
        return null;
    }
}

if (typeof module !== 'undefined') module.exports = { createRound, isWon, roundPoints, pointsSum, encodeRound, decodeRound };
