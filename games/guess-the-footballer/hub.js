// The home page: the day's two challenges in one card, each with its state, one clock for both (Bogdan, 29 Nov).
// Nothing is asked from the database: the states are what this browser kept (daily.js, link.js).
(() => {
    const LINK_RECORD = 'gtf-link-daily'; // written by link.js

    function stored(key) {
        try {
            return JSON.parse(localStorage.getItem(key));
        } catch {
            return null;
        }
    }

    // Until midnight in Romania, when both challenges change.
    function msToMidnight(now = new Date()) {
        const parts = new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Europe/Bucharest', hour: 'numeric', minute: 'numeric', second: 'numeric', hourCycle: 'h23',
        }).formatToParts(now);
        const [h, m, s] = ['hour', 'minute', 'second'].map(type => Number(parts.find(part => part.type === type).value));
        return (86_400 - (h * 3600 + m * 60 + s)) * 1000;
    }

    // "3/6" or "X/6": a tick for a win, a cross for a loss, "Play" if not played yet.
    function paintTile(id, score) {
        const tile = document.getElementById(id);
        if (!tile) return;
        tile.classList.toggle('done', Boolean(score));
        tile.querySelector('.today-state').textContent = score ? `${score.startsWith('X') ? '✗' : '✓'} ${score}` : t('play');
    }

    function paint() {
        const link = stored(LINK_RECORD);
        paintTile('todayPlayer', daily.todayScore());
        paintTile('todayLink', link?.day === daily.romanianDay() ? link.score : null);
    }

    function tick() {
        const clock = document.getElementById('todayClock');
        if (!clock) return;
        const left = msToMidnight();
        clock.textContent = `⏱ ${daily.timeLeft(left)}`;
        if (left <= 1000) setTimeout(paint, 1500); // a new day: both challenges are new
    }

    // The demo shows how a guess reads; after the first round it only pushes the games down.
    if (stored('gtf-played')) document.documentElement.classList.add('returning');

    for (const event of ['DOMContentLoaded', 'languagechange', 'accountchange']) document.addEventListener(event, paint);
    document.addEventListener('DOMContentLoaded', () => {
        tick();
        setInterval(tick, 1000);
    });
})();
