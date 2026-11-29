// Tests for games/guess-the-footballer/link.js and link-i18n.js. Run: node --test tests/
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const link = require('../games/guess-the-footballer/link.js');

const GAME = path.join(__dirname, '..', 'games', 'guess-the-footballer');
const DATA = {
    clubs: { 1: ['Real Madrid', 'la-liga'], 2: ['PSG', 'ligue-1'], 3: ['Juventus', 'serie-a'] },
    players: [['10', 'Kylian Mbappé'], ['11', 'Sergio Ramos'], ['12', 'Ángel Di María'], ['13', 'Danilo (1991)'], ['14', 'Danilo (2001)']],
    pairs: [['1', '2', ['10', '11', '12']], ['1', '3', ['13', '12']], ['2', '3', ['14', '12']]],
    daily: [2, 0],
};
const game = link.prepare(DATA);

test('every valid player is an answer, not just one', () => {
    const [pair] = game.pairs;
    for (const id of ['10', '11', '12']) assert.equal(link.isAnswer(pair, id), true, id);
    assert.equal(link.isAnswer(pair, '13'), false);
});

test('a name is found without its accents, and the year tells two players apart', () => {
    assert.equal(link.findByName(game, 'angel di maria').id, '12');
    assert.equal(link.findByName(game, 'KYLIAN MBAPPE').id, '10');
    assert.equal(link.findByName(game, 'Danilo (2001)').id, '14');
    assert.equal(link.findByName(game, 'Danilo'), null);
    assert.deepEqual(link.suggest(game, 'dani').map(p => p.id), ['13', '14']); // the file's order: most valuable first
    assert.deepEqual(link.suggest(game, 'mar', ['12']).map(p => p.id), []); // already named
    assert.deepEqual(link.suggest(game, 'ramos').map(p => p.id), ['11']); // a surname counts
});

test('everyone gets the same pair on the same day, from the list of the days', () => {
    const first = link.pairOfDay(game, '2026-12-01');
    assert.equal(link.pairOfDay(game, '2026-12-01'), first);
    assert.notEqual(link.pairOfDay(game, '2026-12-02'), first);
    assert.ok([0, 2].includes(first.index));
});

test('a day ends at the first right name or after three wrong ones', () => {
    const [pair] = game.pairs;
    assert.deepEqual(link.dayState(pair, []), { won: false, wrong: 0, left: 3, over: false });
    assert.deepEqual(link.dayState(pair, ['13', '11']), { won: true, wrong: 1, left: 2, over: true });
    assert.deepEqual(link.dayState(pair, ['13', '14', '13']), { won: false, wrong: 3, left: 0, over: true });
    assert.equal(link.shareGrid(pair, ['13', '11']), '❌✅');
});

test('an endless run starts with easy pairs and never repeats one while others are left', () => {
    const seen = new Set();
    const first = link.nextPair(game, seen, () => 0.99);
    assert.ok(DATA.daily.includes(first.index));
    const order = [];
    for (let i = 0; i < 3; i++) {
        const pair = link.nextPair(game, seen, Math.random);
        seen.add(pair.index);
        order.push(pair.index);
    }
    assert.deepEqual([...order].sort(), [0, 1, 2]);
    assert.ok(link.nextPair(game, seen)); // all seen: it starts over instead of stopping
});

test('the countdown reaches midnight in Romania, whatever the visitor\'s time zone', () => {
    const clock = link.romanianClock(new Date('2026-12-01T21:30:00Z')); // 23:30 in Bucharest
    assert.equal(clock.day, '2026-12-01');
    assert.equal(clock.msToMidnight, 30 * 60 * 1000);
    assert.equal(link.romanianClock(new Date('2026-12-01T22:30:00Z')).day, '2026-12-02');
    assert.equal(link.timeLeft(3_723_000), '01:02:03');
});

test('a pair is worth 10 points, 5 more for each clean pair before it in the streak', () => {
    assert.equal(link.pairPoints(1), 10);
    assert.equal(link.pairPoints(2), 15);
    assert.equal(link.pairPoints(4), 25);
    assert.equal(link.pairPoints(0), 10); // a pair found after a mistake starts a new streak
});

test('medals come at 5, 7, 10 and 15 pairs, and the next one is the first not reached', () => {
    assert.equal(link.medalFor(4), null);
    assert.equal(link.medalFor(5).key, 'bronze');
    assert.equal(link.medalFor(9).key, 'silver');
    assert.equal(link.medalFor(30).key, 'legend');
    assert.equal(link.nextMedal(0).key, 'bronze');
    assert.equal(link.nextMedal(7).key, 'gold');
    assert.equal(link.nextMedal(15), null);
});

test('the Link speaks the same four languages, with the same placeholders', () => {
    const page = { documentElement: {}, addEventListener() {}, querySelectorAll: () => [] };
    const code = ['i18n.js', 'link-i18n.js'].map(file => fs.readFileSync(path.join(GAME, file), 'utf8')).join(';\n');
    const translations = vm.runInNewContext(`${code};translations`, { localStorage: { getItem: () => null }, document: page });
    const keys = Object.keys(translations.en).filter(key => key.startsWith('link')).sort();
    const holes = text => (text.match(/\{\w+\}/g) || []).sort();
    for (const language of ['es', 'fr', 'ro']) {
        assert.deepEqual(Object.keys(translations[language]).filter(key => key.startsWith('link')).sort(), keys, language);
        for (const key of keys) assert.deepEqual(holes(translations[language][key]), holes(translations.en[key]), `${language}.${key}`);
    }
});
