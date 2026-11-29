// One engine for every league and season: the URL decides which JSON file to load.
const MAX_ATTEMPTS = 6;
const MAX_SUGGESTIONS = 30;
const DIFFICULTIES = ['easy', 'medium', 'hard']; // each hides only players of its own level (data/fame.csv)
// Each hint unlocks after this many guesses, so the game stays a deduction game; each one opened costs one step.
// "more" is the second clue (the first opens the round for free); the database accepts up to three (game_results.sql).
const HINTS = [
    { key: 'more', after: 1 },
    { key: 'team', after: 2 },
    { key: 'age', after: 4 },
];
const POP_TIME = 1600; // ms the points lost stay on screen
// Letters that Unicode normalization does not reduce to a plain one.
const SPECIAL_LETTERS = { ø: 'o', æ: 'ae', œ: 'oe', ß: 'ss', ł: 'l', đ: 'd', ð: 'd', þ: 'th', ı: 'i' };

const params = new URLSearchParams(location.search);
const requestedLeague = params.get('league') || 'premier-league';
const requestedSeason = params.get('season');
const dailyMode = params.has('daily'); // the league and the player then come from daily.js, and the round is an Easy one
let difficulty = dailyMode ? 'easy' : [params.get('difficulty'), localStorage.getItem('gtf-difficulty')].find(d => DIFFICULTIES.includes(d)) ?? 'medium';

let league, players, targetPlayer;
let clues = {}; // player ID -> [clue 1, clue 2], each a list of facts; seasons without a clues file simply have none
let currentClues = [];
let lastRound = null; // what the result page and the account receive
let roundStart = null; // the promise of this round's row in the account
let rowId = null; // that row, once it exists: leaving now would count as a loss
let started = false; // false: the screen before the round is shown
let saveState = null; // 'saving', 'saved', 'failed' or 'signedOut', shown under the points
let guesses = [];
const revealedHints = new Set();
let roundOver = false;
let message = null; // kept as a key, so it can be redrawn when the language changes
let highlighted = -1;
let animateLast = false; // only a new guess flips; redrawing for another language must not
let today = null; // the round of the day, as daily.js found it; null in every other round
let dailyState = 'loading'; // why the round of the day can or cannot be started, see kickoff.js
let startFailed = false;
let streak = 0; // days guessed in a row, known only with an account
let cardNote = null; // where the player's card stands after a saved round: { albumUrl } or { missing: true }
let yesterday = null; // the player of the day before
let view = null; // the round as the database last described it (server-round.js); null in a round of the day
let deadline = 0; // when the round's time ends, on this browser's clock
let ticking = null; // redraws the seconds left
let waiting = false; // a call to the database is on its way: one guess or hint at a time

const kickoffBox = document.getElementById('kickoff');
const roundBox = document.getElementById('round');
const inputBox = document.getElementById('guessInput');
const resultsBox = document.querySelector('.result-box');
const phone = matchMedia('(max-width: 640px)');
const touch = matchMedia('(pointer: coarse)');
const feedback = document.getElementById('feedback');
const playerInfo = document.getElementById('playerInfo');
const hintsBox = document.getElementById('hints');
const restartContainer = document.getElementById('restartContainer');
const outcomeBox = document.getElementById('outcome');
const revealBox = document.getElementById('reveal');
const attemptCounter = document.getElementById('attemptCounter');
const dayChip = document.getElementById('dayChip');
const nextBox = document.getElementById('dailyNext');
const clockBox = document.getElementById('roundClock');

async function loadLeague() {
    const manifest = await getJson('data/manifest.json');
    if (dailyMode && !(await loadToday())) return buildNavbar(manifest, manifest.defaultSeason);
    const info = manifest.leagues.find(l => l.id === (today?.league ?? requestedLeague)) || manifest.leagues[0];
    const askedSeason = today?.season ?? requestedSeason;
    const season = info.seasons.includes(askedSeason) ? askedSeason : manifest.defaultSeason;
    // Asked together: one after the other, the phone waited for each in turn.
    [league, clues] = await Promise.all([
        getJson(`data/seasons/${season}/${info.id}.json`),
        (manifest.clueSeasons || []).includes(season)
            ? getJson(`data/seasons/${season}/clues/${info.id}.json`).then(data => data.players, () => ({}))
            : {},
        clubBadges.ready,
    ]);
    league.info = info;
    league.seasonUsed = season;
    players = league.players;
    for (const p of players) p.searchName = normalize(p.name);

    showLeagueMark(info.id);
    buildNavbar(manifest, season);
    if (today) openDaily();
    else showKickoff();
    import('./album/reveal.js').then(album => album.preload(), () => {}); // the ticket is then ready when the round ends
}

// False when there is nobody to guess today: the database does not answer, or the calendar has no player.
async function loadToday() {
    render();
    try {
        today = await daily.load();
    } catch (error) {
        console.warn('Player of the day not loaded:', error.message);
    }
    if (!today) {
        dailyState = 'unavailable';
        render();
    }
    return Boolean(today);
}

// The hidden player stays in the database: the page asks it for the round begun here or elsewhere, and for a finished
// one whose code never arrived (the connection was lost at the end).
function openDaily() {
    const finished = today.code ? decodeRound(today.code) : null;
    dailyState = finished || !today.code ? today.state : 'unavailable';
    if (['open', 'elsewhere'].includes(dailyState) || (dailyState === 'done' && !finished)) return resumeDaily();
    if (finished && dailyState !== 'unavailable') showFinished(finished);
    else render();
    loadDailyFacts();
}

function buildNavbar(manifest, season) {
    const menu = document.getElementById('menuContent');
    menu.innerHTML = '';
    const day = document.createElement('a');
    day.href = 'game.html?daily';
    day.setAttribute('data-translate', 'daily');
    day.textContent = t('daily');
    menu.appendChild(day);
    for (const l of manifest.leagues) {
        const a = document.createElement('a');
        a.href = `game.html?league=${l.id}&season=${season}`;
        a.textContent = l.name;
        menu.appendChild(a);
    }
    const album = document.createElement('a');
    album.href = 'album.html';
    album.setAttribute('data-translate', 'album');
    album.textContent = t('album');
    menu.appendChild(album);
    const settings = document.createElement('a');
    settings.href = 'index.html';
    settings.setAttribute('data-translate', 'changeSettings');
    settings.textContent = t('changeSettings');
    menu.appendChild(settings);
    const hub = document.createElement('a');
    hub.href = '../../index.html';
    hub.setAttribute('data-translate', 'allGames');
    hub.textContent = t('allGames');
    menu.appendChild(hub);
}

function showKickoff() {
    started = false;
    render();
}

function setDifficulty(level) {
    difficulty = level;
    localStorage.setItem('gtf-difficulty', level);
    render();
    kickoffBox.querySelector('[aria-pressed="true"]').focus(); // drawing the screen again lost it
}

// The database picks the hidden player and starts the clock; the page learns who it was only at the end.
async function startRound() {
    if (waiting) return;
    waiting = true;
    startFailed = false;
    try {
        const first = await serverRound.start(league.info.id, league.seasonUsed, difficulty);
        beginRound({ target: null, clues: [first.clue], start: Promise.resolve(first.round_id) });
        follow(first);
        render();
    } catch (error) {
        console.warn('Round not started:', error.message);
        startFailed = true;
        if (!started) render();
        else {
            message = { kind: 'error', key: 'roundFailed' }; // "Play again" at the end of a round
            renderMessage();
        }
    } finally {
        waiting = false;
    }
}

// The database's word on the round: the guesses and their tiles, the hints open, the time left, and at the end who it was.
function follow(next) {
    view = next;
    guesses = next.attempts.map(attempt => players.find(p => p.id === attempt.player_id)).filter(Boolean);
    revealedHints.clear();
    for (const key of Object.keys(next.hints)) revealedHints.add(key);
    currentClues = next.clues ?? [next.clue, ...(next.hints.more ? [next.hints.more] : [])];
    deadline = Date.now() + next.seconds_left * 1000;
    if (!next.finished) return startTicking();
    clearInterval(ticking);
    targetPlayer = players.find(p => p.id === next.player_id);
    endRound();
}

// The round's time, counted from the seconds the database gave; at zero the database says how the round ended.
function startTicking() {
    clearInterval(ticking);
    const draw = () => {
        const left = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
        clockBox.textContent = `⏱ ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
        clockBox.classList.toggle('late', left <= 10);
        if (left > 0 || roundOver) return;
        clearInterval(ticking);
        timeUp();
    };
    draw();
    ticking = setInterval(draw, 250);
}

async function timeUp() {
    const asked = view;
    try {
        const next = await serverRound.get(asked.round_id);
        if (view !== asked || roundOver) return;
        follow(next);
    } catch (error) {
        console.warn('Round not checked:', error.message);
        message = { kind: 'error', key: 'roundFailed' };
    }
    render();
}

// The round of the day waits for the database, which fixes the day and, with an account, allows only one.
async function startDaily() {
    kickoffBox.querySelector('.start-button').disabled = true;
    try {
        const first = await serverRound.startDay();
        if (first.daily_on !== today.day) return location.reload(); // midnight passed while the page was open
        playDaily(first);
    } catch (error) {
        console.warn('Round of the day not started:', error.message);
        startFailed = true;
        render();
    }
}

// A round kept by its ID (a visitor's, or an account's) is asked for directly; otherwise the database gives back the
// account's round of today.
async function resumeDaily() {
    dailyState = 'loading';
    render();
    try {
        const first = today.roundId ? await serverRound.get(today.roundId) : await serverRound.startDay();
        if (first.daily_on !== today.day) throw new Error(`round of ${first.daily_on}, not ${today.day}`);
        playDaily(first);
    } catch (error) {
        console.warn('Round of the day not resumed:', error.message);
        // Begun before the site moved to the server (no secret for it): it ends in the browser, as it began.
        const target = players.find(p => p.id === today.playerId);
        if (today.state === 'open' && target) return resumeBrowserDaily(target);
        dailyState = 'unavailable';
        render();
    }
    loadDailyFacts();
}

function playDaily(first) {
    daily.track(today.day, today.userId, first.round_id);
    beginRound({ target: null, clues: [first.clue], start: Promise.resolve(first.round_id) });
    follow(first);
    render();
}

function resumeBrowserDaily(target, roundId = today.roundId) {
    const made = (today.guesses ?? []).map(id => players.find(p => p.id === id)).filter(Boolean);
    beginRound({ target, clues: cluesOf(target), start: Promise.resolve(roundId), made, hints: today.hints ?? [] });
}

function beginRound({ target, clues, start, made = [], hints = [] }) {
    started = true;
    view = null;
    clearInterval(ticking);
    guesses = [...made];
    lastRound = null;
    revealedHints.clear();
    for (const key of hints) revealedHints.add(key);
    roundOver = false;
    message = null;
    saveState = null;
    cardNote = null;
    rowId = null;
    targetPlayer = target;
    currentClues = clues;
    roundStart = start;
    start.then(id => {
        if (start === roundStart) rowId = id;
    }, () => {}); // a failure is reported when the round ends; an abandoned round has nobody to tell
    inputBox.disabled = false;
    inputBox.value = '';
    restartContainer.innerHTML = '';
    revealBox.replaceChildren();
    closeSuggestions();
    render();
    focusInput();
}

// Every player has his own two clues, chosen for his level (scripts/build_clues.py), so a round of the day is the same for all.
function cluesOf(player) {
    return clues[player.id] ?? [];
}

// After a reload, the round of the day goes on from here.
function keepProgress() {
    if (today) daily.keep(today.day, guesses, [...revealedHints]);
}

function focusInput() {
    // On phones this would open the keyboard over the result of the guess.
    if (matchMedia('(pointer: fine)').matches) inputBox.focus();
}

// "Ødegaard" and "odegaard", "Alexander-Arnold" and "alexander arnold" must match.
function normalize(text) {
    return text
        .toLowerCase()
        .normalize('NFD')
        .replace(/[̀-ͯ]/g, '')
        .replace(/[øæœßłđðþı]/g, letter => SPECIAL_LETTERS[letter])
        .replace(/['’.]/g, '')
        .replace(/-/g, ' ')
        .trim();
}

function findPlayerByName(name) {
    const wanted = normalize(name);
    return players.find(p => p.searchName === wanted);
}

// Autocomplete
function matchRank(player, input) {
    if (player.searchName === input) return -1;
    if (player.searchName.startsWith(input)) return 0;
    return ` ${player.searchName}`.includes(` ${input}`) ? 1 : 2; // a surname beats the middle of a word
}

function closeSuggestions() {
    resultsBox.innerHTML = '';
    highlighted = -1;
}

function showSuggestions() {
    closeSuggestions();
    const input = normalize(inputBox.value);
    if (!input) return;
    const matches = players
        .filter(p => p.searchName.includes(input) && !guesses.includes(p))
        .sort((a, b) => matchRank(a, input) - matchRank(b, input))
        .slice(0, MAX_SUGGESTIONS);
    if (!matches.length) return;

    const list = document.createElement('ul');
    for (const p of matches) {
        const li = document.createElement('li');
        li.dataset.name = p.name;
        const name = document.createElement('span');
        name.className = 'suggestion-name';
        name.textContent = p.name;
        const team = document.createElement('small');
        team.textContent = p.team;
        name.appendChild(team);
        li.append(createAvatar(p), name, createTeamLogo(p.team, 'team-logo-small'));
        list.appendChild(li);
    }
    resultsBox.appendChild(list);
    fitSuggestions();
    highlight(0, false); // Enter picks the highlighted name
}

function highlight(index, scroll = true) {
    const items = [...resultsBox.querySelectorAll('li')];
    highlighted = index;
    items.forEach((li, i) => li.classList.toggle('active', i === index));
    if (scroll) items[index]?.scrollIntoView({ block: 'nearest' });
}

inputBox.addEventListener('input', showSuggestions);

// With the keyboard open a phone hides the header and the legend and draws the clue and the hints smaller, so the field and
// the guesses stay in sight.
function setTyping(on) {
    document.body.classList.toggle('typing', on);
    renderClue();
    fitSuggestions();
}

function fitSuggestions() {
    if (!document.body.classList.contains('typing')) return;
    const room = (window.visualViewport?.height ?? innerHeight) - inputBox.getBoundingClientRect().bottom - 12;
    resultsBox.style.setProperty('--room', `${Math.max(104, Math.min(300, room))}px`);
}

inputBox.addEventListener('focus', () => {
    if (!phone.matches || !touch.matches || !started || roundOver) return;
    setTyping(true);
    requestAnimationFrame(() => scrollTo(0, 0));
});
inputBox.addEventListener('blur', () => setTyping(false));
window.visualViewport?.addEventListener('resize', fitSuggestions);

// A tap on a name must not close the keyboard.
resultsBox.addEventListener('mousedown', event => event.preventDefault());

resultsBox.addEventListener('click', event => {
    const li = event.target.closest('li[data-name]');
    if (!li) return;
    inputBox.value = li.dataset.name;
    checkGuess();
});

// One tap empties the field: with 90 seconds per round, holding the delete key costs seconds.
const clearButton = document.getElementById('guessClear');
clearButton.addEventListener('mousedown', event => event.preventDefault()); // the keyboard stays open
clearButton.addEventListener('click', () => {
    inputBox.value = '';
    closeSuggestions();
    inputBox.focus();
});

inputBox.addEventListener('keydown', event => {
    const items = [...resultsBox.querySelectorAll('li')];
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        if (!items.length) return;
        if (event.key === 'ArrowDown') highlight((highlighted + 1) % items.length);
        else highlight(highlighted <= 0 ? items.length - 1 : highlighted - 1);
    } else if (event.key === 'Enter') {
        if (highlighted >= 0) inputBox.value = items[highlighted].dataset.name;
        checkGuess();
    } else if (event.key === 'Escape') {
        closeSuggestions();
    }
});

document.addEventListener('click', event => {
    if (!event.target.closest('.Guess')) closeSuggestions();
});

// Game logic
function checkGuess() {
    const guessedPlayer = findPlayerByName(inputBox.value);
    closeSuggestions();
    if (!guessedPlayer) {
        message = { kind: 'error', key: 'notFound' }; // typos don't consume attempts
        renderMessage();
        return;
    }
    if (guesses.includes(guessedPlayer)) {
        message = { kind: 'error', key: 'alreadyGuessed', params: { name: guessedPlayer.name } };
        inputBox.value = '';
        renderMessage();
        return;
    }

    inputBox.value = '';
    if (view) return guessOnServer(guessedPlayer);
    guesses.push(guessedPlayer);
    animateLast = true;
    keepProgress();
    if (guessedPlayer === targetPlayer || guesses.length >= MAX_ATTEMPTS) {
        endRound();
    } else {
        message = attemptsLeft();
        focusInput();
    }
    render();
}

function attemptsLeft() {
    const left = MAX_ATTEMPTS - guesses.length;
    return left === 1 ? { kind: 'error', key: 'incorrectLast' } : { kind: 'error', key: 'incorrect', params: { n: left } };
}

async function guessOnServer(player) {
    waiting = true;
    const asked = view;
    try {
        const next = await serverRound.guess(asked.round_id, player.id);
        if (view !== asked) return; // the time ran out meanwhile, or another round began
        animateLast = next.attempts.length > guesses.length;
        follow(next);
        if (!roundOver) {
            message = attemptsLeft();
            focusInput();
        }
    } catch (error) {
        console.warn('Guess not sent:', error.message);
        message = { kind: 'error', key: 'roundFailed' };
    } finally {
        waiting = false;
    }
    render();
}

// The player's own calendar day, not the UTC one.
function localDate() {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`;
}

function endRound() {
    roundOver = true;
    try {
        localStorage.setItem('gtf-played', '1'); // the home page shows its demo only until the first round (hub.js)
    } catch {
        // a private window keeps nothing: the demo simply stays
    }
    lastRound = createRound({
        league: league.info.id,
        season: league.seasonUsed,
        difficulty,
        date: today?.day ?? localDate(),
        max: MAX_ATTEMPTS,
        hints: [...revealedHints],
        target: targetPlayer,
        guesses,
        clues: currentClues,
    });
    if (today) daily.finish(lastRound);
    revealAfter(view ? saveServerRound(lastRound) : saveRound(roundStart, lastRound), lastRound);
    showEnd();
}

// A round of the day that is already over: drawn again from its code, as on the result page.
function showFinished(round) {
    started = roundOver = true;
    lastRound = round;
    targetPlayer = round.target;
    guesses = round.guesses;
    currentClues = round.clues;
    if (dailyState === 'unsaved') { // the connection was lost at the end of the round
        roundStart = Promise.resolve(today.roundId);
        revealAfter(saveRound(roundStart, round), round);
    } else {
        if (today.guest) saveState = currentUser ? 'guest' : 'signedOut';
        else if (currentUser) {
            saveState = 'saved';
            loadCardNote(round);
        }
        showReveal();
    }
    showEnd();
    render();
}

function showEnd() {
    message = { kind: isWon(lastRound) ? 'success' : 'error' };
    inputBox.blur();
    inputBox.disabled = true;
    if (phone.matches) scrollTo(0, 0);
    const shareButton = document.createElement('button');
    shareButton.className = today ? 'primary-button' : 'secondary-button';
    shareButton.setAttribute('data-translate', 'shareShort');
    shareButton.textContent = t('shareShort');
    shareButton.addEventListener('click', () => shareResult(shareButton));
    if (today) {
        const play = document.createElement('a');
        play.className = 'secondary-button';
        play.href = 'index.html';
        play.setAttribute('data-translate', 'resultPlay');
        play.textContent = t('resultPlay');
        restartContainer.replaceChildren(shareButton, play);
        return;
    }
    const restartButton = document.createElement('button');
    restartButton.className = 'primary-button';
    restartButton.setAttribute('data-translate', 'restart');
    restartButton.textContent = t('restart');
    restartButton.addEventListener('click', startRound);
    const changeButton = document.createElement('button');
    changeButton.className = 'link-button';
    changeButton.setAttribute('data-translate', 'changeDifficulty');
    changeButton.textContent = t('changeDifficulty');
    changeButton.addEventListener('click', () => {
        showKickoff();
        kickoffBox.querySelector('.start-button').focus(); // the button just pressed is gone
        scrollTo(0, 0);
    });
    restartContainer.append(restartButton, shareButton, changeButton);
}

const CARD_WAIT = 3000; // ms; a slow connection must not hold the answer back for longer

// A saved win turns its card over in a window of its own; the same ticket in the page would spoil that moment.
function revealAfter(saved, round) {
    const show = () => {
        if (lastRound === round && !revealBox.hasChildNodes()) showReveal();
    };
    if (!isWon(round)) return show();
    saved.then(show);
    setTimeout(show, CARD_WAIT);
}

function showReveal() {
    const win = isWon(lastRound) ? { guesses: guesses.length, date: today ? daily.dateOf(today.day) : new Date() } : null;
    revealBox.replaceChildren(createReveal(targetPlayer, { season: league.seasonUsed, win, lost: !win, compact: phone.matches }));
}

async function saveRound(start, round) {
    const setState = state => {
        if (start !== roundStart) return; // "Restart" was pressed meanwhile: this message belongs to the old round
        saveState = state;
        renderMessage();
    };
    try {
        const roundId = await start;
        if (!roundId && currentUser) return setState(today ? 'guest' : null);
        if (!roundId) return setState('signedOut');
        setState('saving');
        await saveRoundEnd(roundId, round);
        setState('saved');
        if (today) loadDailyFacts();
        loadCardNote(round);
        if (isWon(round) && round.target.id) {
            // The round is saved either way; without its card the result still shows as before.
            await import('./album/round-win.js')
                .then(album => album.showRoundCard(round, roundId, () => lastRound === round))
                .catch(error => console.warn('Card not shown:', error.message));
        }
    } catch (error) {
        console.warn('Round not saved:', error.message);
        setState('failed');
    }
}

// The database has the result already; the page adds the code the profile opens, then turns the card over.
async function saveServerRound(round) {
    const roundId = view.round_id;
    if (view.points !== roundPoints(round)) console.warn(`Points differ: database ${view.points}, game ${roundPoints(round)}`);
    saveState = currentUser ? 'saved' : 'signedOut'; // a visitor's round counts for nothing
    renderMessage();
    if (!currentUser) return;
    try {
        await serverRound.saveCode(roundId, encodeRound(round));
    } catch (error) {
        console.warn('Round code not saved:', error.message); // the result stays; only the profile link is missing
    }
    loadCardNote(round);
    if (isWon(round) && round.target.id) {
        await import('./album/round-win.js')
            .then(album => album.showRoundCard(round, roundId, () => lastRound === round))
            .catch(error => console.warn('Card not shown:', error.message));
    }
}

// An extra under the result: without it the round is still whole.
async function loadCardNote(round) {
    try {
        if (!round.target.id) return;
        const won = isWon(round);
        if (!won && (await hasCard(round.target.id))) return;
        const { findCard } = await import('./album/data.js');
        const found = await findCard(round.target, round.season);
        if (!found || lastRound !== round) return;
        cardNote = won ? { albumUrl: `album.html#/${found.league.id}/${found.clubId}` } : { missing: true };
        renderMessage();
    } catch (error) {
        console.warn('Card note not shown:', error.message);
    }
}

// Colours only, never names, so the text does not spoil the answer; the link opens the full round.
function shareText() {
    const won = isWon(lastRound);
    const matched = (p, i, key) => (view ? view.attempts[i][key] === 'match' : isMatch(p, targetPlayer, key));
    const rows = guesses.map((p, i) => ATTRIBUTES.map(({ key }) => (matched(p, i, key) ? '🟩' : '⬜')).join(''));
    const hints = lastRound.hints.length ? ` · 💡${lastRound.hints.length}` : '';
    const score = `${won ? guesses.length : 'X'}/${MAX_ATTEMPTS}${hints}`;
    // Everyone guesses the same player today, so this link leads to the round, not to a page with the answer in it.
    if (today) {
        const day = daily.dateOf(today.day).toLocaleDateString(currentLanguage, { day: 'numeric', month: 'short', year: 'numeric' });
        return [
            `Guess the Footballer · ${t('daily')} · ${day}`,
            `${league.info.name} · ${score}${streak > 1 ? ` · 🔥${streak}` : ''}`,
            ...rows,
            new URL('game.html?daily', location.href).href,
        ].join('\n');
    }
    const link = new URL('result.html', location.href);
    link.searchParams.set('r', encodeRound(lastRound));
    return [
        `Guess the Footballer · ${league.info.name} ${league.seasonUsed} · ${t(difficulty)}`,
        `${score} · ${t('pointsLine', { n: roundPoints(lastRound) })}`,
        ...rows,
        link.href,
    ].join('\n');
}

async function shareResult(button) {
    const text = shareText();
    try {
        // Phones open their share sheet; desktops copy, because the Windows share sheet has few useful targets.
        if (navigator.share && matchMedia('(pointer: coarse)').matches) {
            await navigator.share({ text });
            return;
        }
        await navigator.clipboard.writeText(text);
        button.textContent = t('copied');
    } catch (error) {
        if (error.name !== 'AbortError') window.prompt(t('share'), text);
    }
}

// Rendering
function renderHead() {
    const chip = document.getElementById('difficultyChip');
    chip.className = `difficulty-chip difficulty-${difficulty}`;
    chip.textContent = t(difficulty);
    chip.hidden = dailyMode && !today;
    const titles = (dailyMode ? [t('daily'), league?.info?.name] : [league.info.name, league.seasonUsed]).filter(Boolean);
    document.getElementById('gameSubtitle').textContent = titles.join(' · ');
    document.title = `${titles.join(' ')} — Guess the Footballer`;
    dayChip.hidden = !today;
    if (today) dayChip.textContent = daily.dateOf(today.day).toLocaleDateString(currentLanguage, { day: 'numeric', month: 'short' });
}

function dailyFacts() {
    return { streak, yesterday, countdown: daily.createCountdown(today.endsAt) };
}

function createKickoff() {
    if (!dailyMode) {
        return kickoff.create({ difficulty, attempts: MAX_ATTEMPTS, failed: startFailed, onDifficulty: setDifficulty, onStart: startRound });
    }
    return kickoff.createDaily({
        state: dailyState,
        league: today && league?.info?.name,
        attempts: MAX_ATTEMPTS,
        failed: startFailed,
        facts: today && dailyFacts(),
        onStart: startDaily,
    });
}

// The streak and yesterday's player are extras: the page is shown without waiting for them.
async function loadDailyFacts() {
    const [stats, before] = await Promise.allSettled([
        currentUser ? loadDailyStats() : null,
        started || yesterday ? yesterday : daily.yesterday(today.day),
    ]);
    streak = stats.value?.current_streak ?? 0;
    yesterday = before.value ?? null;
    if (roundOver) renderMessage();
    else kickoffBox.querySelector('.daily-facts')?.replaceWith(kickoff.createFacts(dailyFacts()));
}

function render() {
    renderHead();
    kickoffBox.hidden = started;
    roundBox.hidden = attemptCounter.hidden = !started;
    clockBox.hidden = !started || !view || roundOver;
    clockBox.setAttribute('aria-label', t('timeLeft'));
    if (!started) {
        kickoffBox.replaceChildren(...createKickoff());
        return;
    }
    outcomeBox.classList.toggle('over', roundOver);
    document.body.classList.toggle('round-over', roundOver);
    nextBox.replaceChildren(...(today && roundOver ? [daily.createCountdown(today.endsAt)] : []));
    attemptCounter.textContent = `${t('guesses')}: ${guesses.length}/${MAX_ATTEMPTS}`;
    renderClue();
    renderMessage();
    renderHints();
    renderAttempts();
}

function renderClue() {
    const card = createClueCard(currentClues, difficulty, { more: revealedHints.has('more') });
    document.getElementById('clue').replaceChildren(...(card ? [card] : []));
    if (card) addClueUnlock(card);
    const text = card?.querySelector('.clue-text');
    if (!text || !document.body.classList.contains('typing') || text.scrollHeight <= text.clientHeight + 2) return;
    const more = document.createElement('button');
    more.type = 'button';
    more.className = 'clue-more';
    more.textContent = '▾';
    more.setAttribute('aria-label', t('moreText'));
    more.addEventListener('mousedown', event => event.preventDefault()); // the keyboard stays open
    more.addEventListener('click', () => {
        card.classList.add('whole');
        more.remove();
        fitSuggestions();
    });
    card.append(more);
}

function renderMessage() {
    feedback.innerHTML = '';
    if (!message) return;
    feedback.className = `feedback-${message.kind}`;
    feedback.classList.toggle('attempts-left', ['incorrect', 'incorrectLast'].includes(message.key));
    if (!roundOver) {
        const text = document.createElement('strong');
        text.textContent = t(message.key, message.params);
        feedback.append(text);
        return;
    }
    const won = isWon(lastRound);
    addLine('end-title', won ? t('foundIn', { n: guesses.length }) : t(view?.timed_out ? 'timeUpTitle' : 'notFoundTitle'));
    addLine('end-name', targetPlayer.name);
    if (won) {
        addLine('points-earned', t('pointsLine', { n: roundPoints(lastRound) }));
        const sum = pointsSum(lastRound);
        if (sum) addLine('end-sum', sum);
    }
    if (today && streak) {
        const days = document.createElement('div');
        days.className = 'daily-streak';
        days.textContent = t('dailyStreak', { n: streak });
        feedback.append(days);
    }
    if (saveState) feedback.append(createSaveStatus());
    if (cardNote?.missing) addLine('end-sum', t('noNewCard'));
    if (cardNote?.albumUrl) {
        const link = document.createElement('a');
        link.className = 'end-album';
        link.href = cardNote.albumUrl;
        link.textContent = `${t('seeInAlbum')} ›`;
        feedback.append(link);
    }
}

function addLine(className, text) {
    const line = document.createElement('div');
    line.className = className;
    line.textContent = text;
    feedback.append(line);
}

const SAVE_TEXT = { saving: 'roundSaving', saved: 'roundSaved', failed: 'roundNotSaved', signedOut: 'signInToSave', guest: 'dailyGuestRound' };

function createSaveStatus() {
    const status = document.createElement('div');
    status.className = `save-status save-${saveState}`;
    if (saveState !== 'signedOut') {
        status.textContent = t(SAVE_TEXT[saveState]);
        return status;
    }
    const link = document.createElement('button');
    link.type = 'button';
    link.className = 'link-button';
    link.textContent = t('signIn');
    link.addEventListener('click', signIn);
    status.append(`${t(SAVE_TEXT.signedOut)} `, link);
    return status;
}

function renderHints() {
    hintsBox.innerHTML = '';
    if (roundOver) return;
    for (const { key, after } of HINTS) {
        if (key !== 'more') hintsBox.appendChild(createHint(key, after)); // the second clue opens from its card
    }
}

// The second clue opens at the bottom of the scouting report, where it will appear (Bogdan, 29 Nov).
// A player the data knows little about has one clue; in a round on the server only the database knows how many.
function addClueUnlock(card) {
    const count = view ? view.clue_count : currentClues.length;
    if (roundOver || revealedHints.has('more') || !(count >= 2)) return;
    const { after } = HINTS.find(hint => hint.key === 'more');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'clue-unlock';
    if (guesses.length < after) {
        button.disabled = true;
        button.textContent = `🔒 ${t('hintMore')} · ${after === 1 ? t('hintAfterOne') : t('hintAfter', { n: after })}`;
    } else {
        const cost = hintCost();
        button.textContent = `💡 ${t('showClue2')}${cost ? ` · ${t('hintCost', { n: cost })}` : ''}`;
        button.addEventListener('mousedown', event => event.preventDefault()); // the keyboard stays open
        button.addEventListener('click', () => openHint('more', cost, button.offsetLeft + button.offsetWidth / 2));
    }
    card.append(button);
}

// Opens a hint, then shows what it cost where it was opened.
async function openHint(key, cost, over) {
    if (view) {
        if (waiting || !(await openOnServer(key))) return;
    } else {
        revealedHints.add(key);
        keepProgress();
    }
    renderHints();
    renderClue();
    showPointsLost(cost, over, key === 'more' ? document.querySelector('#clue .clue-card') : hintsBox);
}

// What the next guess would bring if it found the player, with this many hints open (the rule of roundPoints()).
function pointsIfFoundNext(hintsOpen) {
    const halfSteps = Math.max(2, 2 * (MAX_ATTEMPTS - guesses.length) - hintsOpen);
    return POINT_STEP / 2 * DIFFICULTY_MULTIPLIER[difficulty] * halfSteps;
}

function hintCost() {
    return pointsIfFoundNext(revealedHints.size) - pointsIfFoundNext(revealedHints.size + 1);
}

function createHint(key, after) {
    const chip = document.createElement('button');
    chip.type = 'button';
    const label = document.createElement('span');
    label.className = 'hint-label';
    const value = document.createElement('span');
    value.className = 'hint-value';
    const name = t(key);
    if (revealedHints.has(key)) {
        chip.className = 'hint-chip revealed';
        chip.disabled = true;
        label.textContent = name;
        const shown = !view ? targetPlayer[key] : key === 'team' ? view.hints.team.club : view.hints.age;
        if (key === 'team') value.appendChild(createTeamLogo(shown, 'hint-logo'));
        value.append(String(shown));
    } else if (guesses.length >= after) {
        const cost = hintCost();
        chip.className = 'hint-chip ready';
        label.textContent = `💡 ${name}`;
        value.textContent = cost ? `${t('hintShow')} · ${t('hintCost', { n: cost })}` : t('hintShow');
        chip.addEventListener('mousedown', event => event.preventDefault()); // the keyboard stays open
        // The chip is drawn again, so its place is kept first.
        chip.addEventListener('click', () => openHint(key, cost, chip.offsetLeft + chip.offsetWidth / 2));
    } else {
        chip.className = 'hint-chip locked';
        chip.disabled = true;
        label.textContent = `🔒 ${name}`;
        value.textContent = after === 1 ? t('hintAfterOne') : t('hintAfter', { n: after });
    }
    chip.append(label, value);
    return chip;
}

// False when the hint did not open: no connection, or the time ran out meanwhile (the round is then drawn as it ended).
async function openOnServer(key) {
    waiting = true;
    const asked = view;
    try {
        const next = await serverRound.hint(asked.round_id, key);
        if (view !== asked) return false;
        follow(next);
    } catch (error) {
        console.warn('Hint not opened:', error.message);
        message = { kind: 'error', key: 'roundFailed' };
        renderMessage();
        return false;
    } finally {
        waiting = false;
    }
    if (!roundOver) return true;
    render();
    return false;
}

// The points a hint costs, shown for a moment where it was opened (Bogdan, 25 Nov); a win keeps one step, so it can cost nothing.
function showPointsLost(cost, over, box = hintsBox) {
    const pop = document.createElement('div');
    pop.className = 'points-pop';
    pop.style.left = `${over}px`;
    pop.setAttribute('role', 'status');
    const lost = document.createElement('strong');
    lost.textContent = cost ? t('pointsLost', { n: cost }) : t('pointsKept');
    const now = document.createElement('span');
    now.textContent = t('worthNow', { n: pointsIfFoundNext(revealedHints.size) });
    pop.append(lost, now);
    box.append(pop);
    setTimeout(() => pop.remove(), POP_TIME);
}

function renderAttempts() {
    const fresh = animateLast;
    animateLast = false;
    playerInfo.innerHTML = '';
    for (let i = guesses.length - 1; i >= 0; i--) {
        const isNew = fresh && i === guesses.length - 1;
        playerInfo.appendChild(createAttempt(guesses[i], i + 1, { target: targetPlayer, tiles: view?.attempts[i], fresh: isNew }));
    }
}

document.addEventListener('languagechange', () => {
    if (!players && !dailyMode) return;
    render();
    if (started && revealBox.hasChildNodes()) showReveal();
});

document.addEventListener('accountchange', () => {
    // Another account has another round of the day, or none.
    if (today && today.userId !== (currentUser?.id ?? null)) location.reload();
    else if (players && !started) render();
});

// A page closed by mistake would cost a player with an account the round, so the browser asks first.
// The round of the day goes on where it was left.
addEventListener('beforeunload', event => {
    if (started && !roundOver && rowId && !today) event.preventDefault();
});

document.addEventListener('DOMContentLoaded', () => {
    loadLeague().catch(error => {
        console.error('Could not load the league data:', error);
        inputBox.disabled = true;
        kickoffBox.hidden = true;
        roundBox.hidden = false;
        message = { kind: 'error', key: 'loadError' };
        renderMessage();
    });
});
