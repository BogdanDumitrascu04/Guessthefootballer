// Keeps an offline copy of the site (sw.js), which is also what makes pages open at once. The site is not offered
// as an installable app (decided 28 nov): the phone app comes later, from the stores.
{
    const worker = new URL('sw.js', document.currentScript.src);
    if ('serviceWorker' in navigator) {
        addEventListener('load', () => {
            navigator.serviceWorker.register(worker).catch(error => console.warn('No offline copy:', error.message));
        });
        leaveIfMoved(worker);
    }
}

// When the site moves to its own domain, GitHub sends every address there, sw.js included, and a worker is never
// updated through a redirect. The copy is then removed, and the page opened again from the new address.
async function leaveIfMoved(worker) {
    const response = await fetch(new URL('version.json', worker), { method: 'HEAD', cache: 'no-store', redirect: 'manual' }).catch(() => null);
    if (response?.type !== 'opaqueredirect') return;
    await (await navigator.serviceWorker.getRegistration(new URL('./', worker)))?.unregister();
    for (const name of await caches.keys()) if (name.startsWith('gtf-')) await caches.delete(name);
    location.reload();
}
