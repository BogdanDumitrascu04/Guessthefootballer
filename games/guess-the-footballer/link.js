// The Link: two clubs, name a player who played for both. The pairs and every valid answer come from
// data/links/links.json (scripts/build_links.py); the page judges a name only against that list.
// link.html is the pair of the day, the same for everyone (opened from the day's challenges on the home page);
// link.html?endless is the endless run. Both begin with a start screen.
const linkGame = (() => {
    const TRIES = 3; // a day's tries, and the lives of an endless run
    // An endless run gets harder: the round each club level (build_links.py) starts, then both clubs of the last level.
    const LEVEL_FROM_ROUND = [1, 4, 7, 11];
    const BOTH_FROM_ROUND = 14;
    const MAX_SUGGESTIONS = 30;
    const SHOWN_ANSWERS = 12;
    const PAIR_SECONDS = 30; // endless only: the day stays the same calm game for everyone
    const PAIR_POINTS = 10;
    const STREAK_BONUS = 5;
    // Symbolic on the site; real prizes need a run verified on the server, which only the app will have.
    const MEDALS = [
        { pairs: 5, key: 'bronze' },
        { pairs: 7, key: 'silver' },
        { pairs: 10, key: 'gold' },
        { pairs: 15, key: 'legend' },
    ];
    const DAY_RECORD = 'gtf-link-daily';
    const BEST_RECORD = 'gtf-link-best'; // pairs found in the best run
    const BEST_POINTS = 'gtf-link-best-points';
    const CHAIN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round">'
        + '<rect x="2" y="8.5" width="12" height="7" rx="3.5" transform="rotate(-45 12 12)"/>'
        + '<rect x="10" y="8.5" width="12" height="7" rx="3.5" transform="rotate(-45 12 12)"/></svg>';
    const DAY_LENGTH = 86_400_000;
    const SPECIAL_LETTERS = { ø: 'o', æ: 'ae', œ: 'oe', ß: 'ss', ł: 'l', đ: 'd', ð: 'd', þ: 'th', ı: 'i' };

    // The same rules as the search box of the main game (engine.js), so a name is found the same way in both.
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

    // The file, ready to search: players keep the file's order (the most valuable first).
    function prepare(data) {
        const players = data.players.map(([id, name]) => ({ id, name, search: normalize(name) }));
        const pairs = data.pairs.map(([a, b, answers], index) => ({ index, clubs: [a, b], answers }));
        return { clubs: data.clubs, players, byId: new Map(players.map(p => [p.id, p])), pairs, daily: data.daily };
    }

    // One pair a day, from the day's date alone: everyone gets the same one without asking a server.
    function pairOfDay(game, day) {
        const list = game.daily.length ? game.daily : game.pairs.map(pair => pair.index);
        return game.pairs[list[Math.floor(Date.parse(day) / DAY_LENGTH) % list.length]];
    }

    function roundLevel(round) {
        return LEVEL_FROM_ROUND.filter(from => round >= from).length;
    }

    // A pair is as hard as its lesser-known club: with a free partner, early rounds were too hard (Bogdan, 29 Nov).
    function fitsRound(game, pair, round) {
        const level = roundLevel(round);
        const levels = pair.clubs.map(id => game.clubs[id][2]);
        return round >= BOTH_FROM_ROUND ? levels.every(l => l === level) : Math.max(...levels) === level;
    }

    // The next pair of an endless run, never one already seen while others are left. Before the last level it
    // takes pairs of the day, which have more famous answers, and it avoids the clubs just shown.
    function nextPair(game, seen, random = Math.random) {
        const round = seen.size + 1;
        const all = game.pairs.map(pair => pair.index);
        const rest = all.filter(i => !seen.has(i));
        const fitting = rest.filter(i => fitsRound(game, game.pairs[i], round));
        const last = roundLevel(round) === LEVEL_FROM_ROUND.length;
        const famous = last ? [] : fitting.filter(i => game.daily.includes(i));
        const choice = [famous, fitting, rest, all].find(list => list.length);
        const recent = [...seen].slice(-2).flatMap(i => game.pairs[i].clubs);
        const varied = choice.filter(i => !game.pairs[i].clubs.some(club => recent.includes(club)));
        const pool = varied.length ? varied : choice;
        return game.pairs[pool[Math.floor(random() * pool.length)]];
    }

    function isAnswer(pair, playerId) {
        return pair.answers.includes(playerId);
    }

    function matchRank(player, input) {
        if (player.search === input) return -1;
        if (player.search.startsWith(input)) return 0;
        return ` ${player.search}`.includes(` ${input}`) ? 1 : 2; // a surname beats the middle of a word
    }

    // A stable sort keeps the most valuable first among names that match equally well.
    function suggest(game, text, excluded = []) {
        const input = normalize(text);
        if (!input) return [];
        return game.players
            .filter(p => p.search.includes(input) && !excluded.includes(p.id))
            .sort((a, b) => matchRank(a, input) - matchRank(b, input))
            .slice(0, MAX_SUGGESTIONS);
    }

    function findByName(game, text) {
        const wanted = normalize(text);
        return game.players.find(p => p.search === wanted) ?? null;
    }

    // What a day looks like from its guesses (player IDs, in order).
    function dayState(pair, guesses) {
        const won = guesses.some(id => isAnswer(pair, id));
        const wrong = guesses.filter(id => !isAnswer(pair, id)).length;
        return { won, wrong, left: TRIES - wrong, over: won || wrong >= TRIES };
    }

    // ❌❌✅: the tries without the names, so a shared result gives nothing away.
    function shareGrid(pair, guesses) {
        return guesses.map(id => (isAnswer(pair, id) ? '✅' : '❌')).join('');
    }

    function romanianClock(now = new Date()) {
        const parts = new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Europe/Bucharest', year: 'numeric', month: '2-digit', day: '2-digit',
            hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
        }).formatToParts(now);
        const part = type => parts.find(p => p.type === type).value;
        const seconds = Number(part('hour')) * 3600 + Number(part('minute')) * 60 + Number(part('second'));
        return { day: `${part('year')}-${part('month')}-${part('day')}`, msToMidnight: (86_400 - seconds) * 1000 };
    }

    function timeLeft(ms) {
        const seconds = Math.max(0, Math.ceil(ms / 1000));
        return [seconds / 3600, (seconds / 60) % 60, seconds % 60].map(n => String(Math.floor(n)).padStart(2, '0')).join(':');
    }

    // A streak counts the pairs found in a row without a wrong name, a skip or the end of the clock.
    function pairPoints(streak) {
        return PAIR_POINTS + STREAK_BONUS * (Math.max(1, streak) - 1);
    }

    function medalFor(pairs) {
        return MEDALS.filter(medal => pairs >= medal.pairs).at(-1) ?? null;
    }

    function nextMedal(pairs) {
        return MEDALS.find(medal => pairs < medal.pairs) ?? null;
    }

    const logic = {
        TRIES, PAIR_SECONDS, MEDALS, normalize, prepare, pairOfDay, roundLevel, fitsRound, nextPair, isAnswer, suggest,
        findByName, dayState, shareGrid, romanianClock, timeLeft, pairPoints, medalFor, nextMedal,
    };
    if (typeof document === 'undefined' || !document.getElementById('linkGame')) return logic;

    // The page
    const endless = new URLSearchParams(location.search).has('endless');
    const $ = id => document.getElementById(id);
    const input = $('guessInput');
    const resultsBox = document.querySelector('.result-box');
    let game = null;
    let pair = null;
    let guesses = [];
    let highlighted = -1;
    const run = {
        score: 0, points: 0, streak: 0, lives: TRIES, seen: new Set(), solved: false, trail: [],
        deadline: 0, frozen: PAIR_SECONDS, startBest: 0, newBest: false,
    };
    let clock = null;
    let today = null;

    // A private window may refuse to store anything: the game still works, it only forgets.
    function readStored(key) {
        try {
            return JSON.parse(localStorage.getItem(key));
        } catch {
            return null;
        }
    }

    function store(key, value) {
        try {
            localStorage.setItem(key, JSON.stringify(value));
        } catch (error) {
            console.warn('Not kept in this browser:', error.message);
        }
    }

    function roundOver() {
        return endless ? run.solved || run.lives === 0 : dayState(pair, guesses).over;
    }

    function clubCard(clubId) {
        const [name, league] = game.clubs[clubId];
        const card = document.createElement('div');
        card.className = 'link-club';
        leagueMarks.paint(card, league);
        const mark = leagueMarks.create(league);
        const label = document.createElement('strong');
        label.className = 'link-club-name';
        label.textContent = name;
        card.append(...(mark ? [mark] : []), label);
        return card;
    }

    function drawPair() {
        const box = $('linkClubs');
        const joint = document.createElement('span');
        joint.className = 'link-joint';
        joint.setAttribute('aria-hidden', 'true');
        joint.innerHTML = CHAIN;
        box.replaceChildren(clubCard(pair.clubs[0]), joint, clubCard(pair.clubs[1]));
        box.setAttribute('aria-label', game.clubs[pair.clubs[0]][0] + ' + ' + game.clubs[pair.clubs[1]][0]);
    }

    function chip(text, extra = '') {
        const span = document.createElement('span');
        span.className = `counter-chip ${extra}`;
        span.textContent = text;
        return span;
    }

    function drawMeta() {
        const meta = $('linkMeta');
        if (endless) {
            const lives = chip(`${'♥'.repeat(run.lives)}${'♡'.repeat(TRIES - run.lives)}`, 'link-lives');
            lives.setAttribute('aria-label', t('linkLives', { n: run.lives }));
            meta.replaceChildren(
                ...(run.lives > 0 ? [chip('', 'round-clock link-clock')] : []),
                lives,
                chip(t('linkPointsChip', { n: run.points }), 'link-points'),
                ...(run.streak > 1 ? [chip(t('linkStreak', { n: run.streak }), 'link-streak')] : []),
            );
            drawClock();
            drawGoal();
        } else {
            // The tries as dots; once found, how many it took ("3 tries left" stayed after a win).
            const { left, won } = dayState(pair, guesses);
            const status = won
                ? chip(t('linkSolved', { n: guesses.length }), 'link-solved')
                : chip(`${'●'.repeat(left)}${'○'.repeat(TRIES - left)}`, 'link-tries');
            if (!won) status.setAttribute('aria-label', t(left === 1 ? 'linkTriesOne' : 'linkTries', { n: left }));
            meta.replaceChildren(chip(dateLabel(today.day)), status);
        }
    }

    function dateLabel(day) {
        return new Date(`${day}T12:00:00`).toLocaleDateString(currentLanguage, { day: 'numeric', month: 'long' });
    }

    function secondsLeft() {
        return Math.max(0, Math.ceil((run.deadline - Date.now()) / 1000));
    }

    function drawClock() {
        const box = document.querySelector('.link-clock');
        if (!box) return;
        const seconds = clock ? secondsLeft() : run.frozen;
        box.textContent = `⏱ ${seconds}`;
        box.classList.toggle('late', !roundOver() && seconds <= 10);
        box.setAttribute('aria-label', t('linkClockLabel', { n: seconds }));
    }

    // Driven by the deadline, not by counting ticks, so a phone that sleeps the tab still ends the pair on time.
    function startClock() {
        stopClock();
        run.deadline = Date.now() + PAIR_SECONDS * 1000;
        clock = setInterval(() => (secondsLeft() === 0 ? timeUp() : drawClock()), 250);
    }

    function stopClock() {
        if (clock) run.frozen = secondsLeft();
        clearInterval(clock);
        clock = null;
    }

    function timeUp() {
        stopClock();
        closeSuggestions();
        input.value = '';
        loseLife('time');
        if (run.lives > 0) $('linkFeedback').textContent = t('linkTimeUp');
    }

    function medalName(medal) {
        return t(`linkMedal_${medal.key}`);
    }

    function drawGoal() {
        const line = $('linkGoal');
        const next = nextMedal(run.score);
        line.hidden = roundOver() || !next;
        if (next) line.textContent = t('linkGoal', { medal: medalName(next), n: next.pairs, done: run.score });
    }

    // The end of a run: the total, the medals on the way and every pair, so the player sees where it went.
    function drawSummary() {
        const box = document.createElement('div');
        box.className = 'link-summary';
        const total = document.createElement('p');
        total.className = 'link-total';
        const points = document.createElement('strong');
        points.textContent = run.points;
        total.append(points, ` ${t('linkTotal', { n: run.score })}`);
        const ladder = document.createElement('ol');
        ladder.className = 'link-ladder';
        ladder.setAttribute('aria-label', t('linkLadder'));
        for (const medal of MEDALS) {
            const li = document.createElement('li');
            li.className = `medal-${medal.key}${run.score >= medal.pairs ? ' reached' : ''}`;
            const name = document.createElement('strong');
            name.textContent = medalName(medal);
            const pairs = document.createElement('small');
            pairs.textContent = t('linkPairs', { n: medal.pairs });
            li.append(name, pairs);
            ladder.append(li);
        }
        const won = medalFor(run.score);
        const next = nextMedal(run.score);
        const note = document.createElement('p');
        note.className = 'link-medal-note';
        note.textContent = won
            ? t('linkMedalWon', { medal: medalName(won) })
            : t('linkNoMedal', { medal: medalName(next), n: next.pairs });
        box.append(total, ladder, note);
        return box;
    }

    function drawTrail() {
        const box = document.createElement('div');
        box.className = 'link-trail';
        const title = document.createElement('p');
        title.textContent = t('linkTrail');
        const list = document.createElement('ol');
        for (const step of run.trail) {
            const li = document.createElement('li');
            li.className = step.result;
            const mark = document.createElement('span');
            mark.className = 'link-mark';
            mark.setAttribute('aria-hidden', 'true');
            mark.textContent = { right: '✓', wrong: '✗', skip: '»', time: '⏱' }[step.result];
            const text = document.createElement('span');
            text.className = 'link-trail-text';
            const clubs = document.createElement('small');
            clubs.textContent = step.clubs.map(id => game.clubs[id][0]).join(' + ');
            const said = document.createElement('span');
            said.textContent = step.player
                ? game.byId.get(step.player)?.name ?? step.player
                : t(step.result === 'time' ? 'linkTimedOut' : 'linkSkipped');
            text.append(clubs, said);
            const points = document.createElement('span');
            points.className = 'link-trail-points';
            points.textContent = step.points ? `+${step.points}` : '';
            li.append(mark, text, points);
            list.append(li);
        }
        box.append(title, list);
        return box;
    }

    function pop(text) {
        const span = document.createElement('span');
        span.className = 'link-pop';
        span.textContent = text;
        return span;
    }

    function drawGuesses() {
        const list = $('linkGuesses');
        // The right one is in the answers; at the end of a run the trail already shows the wrong ones.
        const over = roundOver();
        const shown = endless && run.lives === 0 ? [] : over ? guesses.filter(id => !isAnswer(pair, id)) : guesses;
        list.replaceChildren(...shown.slice().reverse().map(id => {
            const li = document.createElement('li');
            const right = isAnswer(pair, id);
            li.className = right ? 'right' : 'wrong';
            const mark = document.createElement('span');
            mark.className = 'link-mark';
            mark.setAttribute('aria-hidden', 'true');
            mark.textContent = right ? '✓' : '✗';
            const name = document.createElement('span');
            name.textContent = game.byId.get(id)?.name ?? id;
            const said = document.createElement('span');
            said.className = 'visually-hidden';
            said.textContent = right ? t('linkRightShort') : t('linkWrongShort');
            li.append(mark, name, said);
            return li;
        }));
    }

    function drawAnswers() {
        const box = document.createElement('div');
        box.className = 'link-answers';
        const title = document.createElement('p');
        title.textContent = t('linkAnswers', { n: pair.answers.length });
        const list = document.createElement('ul');
        for (const id of pair.answers.slice(0, SHOWN_ANSWERS)) {
            const li = document.createElement('li');
            li.textContent = game.byId.get(id)?.name ?? id;
            if (guesses.includes(id)) li.className = 'named';
            list.append(li);
        }
        box.append(title, list);
        const more = pair.answers.length - SHOWN_ANSWERS;
        if (more > 0) {
            const line = document.createElement('p');
            line.className = 'link-more';
            line.textContent = t('linkMore', { n: more });
            box.append(line);
        }
        return box;
    }

    function button(textKey, onClick, className = 'primary-button') {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = className;
        b.textContent = t(textKey);
        b.addEventListener('click', onClick);
        return b;
    }

    function countdown() {
        const line = document.createElement('p');
        line.className = 'link-next-day';
        const draw = () => {
            const clock = romanianClock();
            if (clock.day !== today.day) {
                const link = document.createElement('a');
                link.className = 'link-button';
                link.href = 'link.html';
                link.textContent = t('linkReady');
                line.replaceChildren(link);
                return false;
            }
            line.textContent = t('linkNextDay', { time: timeLeft(clock.msToMidnight) });
            return true;
        };
        if (draw()) {
            const timer = setInterval(() => {
                if (!line.isConnected || !draw()) clearInterval(timer);
            }, 1000);
        }
        return line;
    }

    async function share() {
        const [a, b] = pair.clubs.map(id => game.clubs[id][0]);
        const { won } = dayState(pair, guesses);
        const text = `${t('linkDaily')} · ${dateLabel(today.day)}\n${a} + ${b}\n${shareGrid(pair, guesses)} ${won ? guesses.length : 'X'}/${TRIES}`;
        const url = new URL('link.html', location.href).href;
        try {
            if (navigator.share) {
                await navigator.share({ text, url });
                return;
            }
            await navigator.clipboard.writeText(`${text}\n${url}`);
            $('linkFeedback').textContent = t('linkCopied');
        } catch (error) {
            if (error.name !== 'AbortError') console.warn('Not shared:', error.message);
        }
    }

    function drawOutcome() {
        const box = $('linkOutcome');
        const feedback = $('linkFeedback');
        const actions = $('linkActions');
        box.querySelectorAll('.link-answers, .link-summary, .link-trail').forEach(old => old.remove());
        actions.replaceChildren();
        document.body.classList.toggle('round-over', roundOver());
        input.disabled = roundOver();
        if (!roundOver()) {
            if (endless) actions.append(button('linkSkip', skip, 'secondary-button'));
            return;
        }
        const found = guesses.find(id => isAnswer(pair, id));
        if (endless) {
            if (run.solved) {
                const step = run.trail.at(-1);
                feedback.textContent = `${t('linkRight', { name: game.byId.get(found).name })} `;
                feedback.append(pop(`+${step.points}`));
                actions.append(button('linkNext', nextRound));
            } else {
                feedback.textContent = t(run.newBest ? 'linkNewBest' : 'linkGameOver');
                actions.append(button('linkAgain', newRun));
                actions.before(drawSummary());
                actions.after(drawAnswers(), drawTrail());
                return;
            }
        } else {
            feedback.textContent = found ? t('linkRight', { name: game.byId.get(found).name }) : t('linkLost');
            actions.append(button('shareShort', share));
            const other = document.createElement('a');
            other.className = 'secondary-button';
            other.href = 'link.html?endless';
            other.textContent = t('linkPlayEndless');
            actions.append(other, countdown());
        }
        actions.after(drawAnswers()); // the buttons stay right under the message, in sight on a phone
    }

    function draw() {
        drawPair();
        drawMeta();
        drawGuesses();
        drawOutcome();
    }

    function closeSuggestions() {
        resultsBox.replaceChildren();
        highlighted = -1;
    }

    function showSuggestions() {
        closeSuggestions();
        const matches = suggest(game, input.value, guesses);
        if (!matches.length) return;
        const list = document.createElement('ul');
        list.setAttribute('role', 'listbox');
        for (const p of matches) {
            const li = document.createElement('li');
            li.dataset.id = p.id;
            li.setAttribute('role', 'option');
            li.textContent = p.name;
            list.append(li);
        }
        resultsBox.append(list);
        highlight(0, false);
    }

    function highlight(index, scroll = true) {
        const items = [...resultsBox.querySelectorAll('li')];
        highlighted = index;
        items.forEach((li, i) => li.classList.toggle('active', i === index));
        if (scroll) items[index]?.scrollIntoView({ block: 'nearest' });
    }

    function guess(player) {
        closeSuggestions();
        const feedback = $('linkFeedback');
        if (!player) {
            feedback.textContent = t('notFound');
            return;
        }
        if (guesses.includes(player.id)) {
            feedback.textContent = t('alreadyGuessed', { name: player.name });
            return;
        }
        input.value = '';
        guesses.push(player.id);
        const right = isAnswer(pair, player.id);
        if (endless) {
            if (right) {
                stopClock();
                run.solved = true;
                run.score += 1;
                run.streak += 1;
                const points = pairPoints(run.streak);
                run.points += points;
                run.trail.push({ clubs: pair.clubs, result: 'right', player: player.id, points });
                // Kept even if the tab is closed mid-run.
                if (run.score > (readStored(BEST_RECORD) ?? 0)) store(BEST_RECORD, run.score);
                if (run.points > (readStored(BEST_POINTS) ?? 0)) store(BEST_POINTS, run.points);
            } else {
                run.streak = 0;
                if (run.lives === 1) {
                    stopClock();
                    run.trail.push({ clubs: pair.clubs, result: 'wrong', player: player.id, points: 0 });
                }
                run.lives -= 1;
                if (run.lives === 0) endRun();
            }
        } else {
            // The score is for the home page, which shows the day's challenges without loading the pairs.
            const { over, won } = dayState(pair, guesses);
            const score = over ? `${won ? guesses.length : 'X'}/${TRIES}` : null;
            store(DAY_RECORD, { day: today.day, pair: pair.clubs.join('-'), guesses, score });
        }
        feedback.textContent = right ? '' : t('linkWrong', { name: player.name });
        draw();
        if (!roundOver()) input.focus();
    }

    function endRun() {
        stopClock();
        run.newBest = run.points > run.startBest;
    }

    // A skip or the end of the clock: the pair is lost with a life, and the streak with it.
    function loseLife(result) {
        stopClock();
        run.lives -= 1;
        run.streak = 0;
        run.trail.push({ clubs: pair.clubs, result, player: null, points: 0 });
        $('linkFeedback').textContent = '';
        if (run.lives === 0) {
            endRun();
            draw();
            return;
        }
        nextRound();
    }

    function skip() {
        loseLife('skip');
    }

    function nextRound() {
        pair = nextPair(game, run.seen);
        run.seen.add(pair.index);
        run.solved = false;
        guesses = [];
        $('linkFeedback').textContent = '';
        startClock();
        draw();
        input.focus();
    }

    function newRun() {
        Object.assign(run, {
            score: 0, points: 0, streak: 0, lives: TRIES, seen: new Set(), trail: [],
            startBest: readStored(BEST_POINTS) ?? 0, newBest: false,
        });
        nextRound();
    }

    function startDay() {
        today = romanianClock();
        pair = pairOfDay(game, today.day);
        const record = readStored(DAY_RECORD);
        // The file may change between two visits; old guesses only count for the same two clubs.
        guesses = record?.day === today.day && record.pair === pair.clubs.join('-') ? record.guesses : [];
        draw();
    }

    let starting = null; // what the start button begins, while the start screen is shown

    function showStart(begin) {
        starting = begin;
        $('linkStartMode').textContent = endless ? t('linkEndless') : t('linkDaily');
        $('linkStartInfo').textContent = endless ? t('linkEndlessInfo') : t('linkDayInfo');
        $('linkStartChips').replaceChildren(endless
            ? chip(t('linkBest', { n: readStored(BEST_POINTS) ?? 0 }), 'link-start-best')
            : chip(dateLabel(today.day)));
        $('linkStart').hidden = false;
    }

    function play(begin) {
        starting = null;
        $('linkStart').hidden = true;
        $('linkPlay').hidden = false;
        begin();
    }

    $('linkStartButton').addEventListener('click', () => play(starting));
    input.addEventListener('input', showSuggestions);
    resultsBox.addEventListener('mousedown', event => event.preventDefault()); // a tap on a name keeps the keyboard open
    resultsBox.addEventListener('click', event => {
        const li = event.target.closest('li[data-id]');
        if (li) guess(game.byId.get(li.dataset.id));
    });
    input.addEventListener('keydown', event => {
        const items = [...resultsBox.querySelectorAll('li')];
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            if (!items.length) return;
            const step = event.key === 'ArrowDown' ? 1 : -1;
            highlight((highlighted + step + items.length) % items.length);
        } else if (event.key === 'Enter') {
            event.preventDefault();
            const chosen = items[highlighted];
            guess(chosen ? game.byId.get(chosen.dataset.id) : findByName(game, input.value));
        } else if (event.key === 'Escape') {
            closeSuggestions();
        }
    });
    input.addEventListener('blur', closeSuggestions);
    document.addEventListener('languagechange', () => {
        if (starting) showStart(starting);
        else if (game && pair) draw();
    });

    document.addEventListener('DOMContentLoaded', async () => {
        try {
            const response = await fetch('../../data/links/links.json');
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            game = prepare(await response.json());
        } catch (error) {
            console.error('Link game not loaded:', error);
            $('linkPlay').hidden = false;
            $('linkFeedback').textContent = t('linkUnavailable');
            input.disabled = true;
            return;
        }
        if (endless) return showStart(newRun);
        today = romanianClock();
        const record = readStored(DAY_RECORD);
        if (record?.day === today.day && record.guesses?.length) return play(startDay); // a day already begun goes on
        showStart(startDay);
    });

    return logic;
})();

if (typeof module !== 'undefined') module.exports = linkGame;
