# Guess the Footballer — harta pentru Claude

Proiect de portofoliu al lui Bogdan (repo public pe `BogdanDumitrascu04`, link în CV). Comunicarea în română. Buget: **0 €**. Live: https://bogdandumitrascu04.github.io/Guessthefootballer/ (branch `master`).

Platformă cu 3 jocuri pe **aceeași bază** de jucători (Supabase): 1. ghicește jucătorul pe sezoane (Wordle cu fotbaliști, vanilla JS); 2. higher or lower pe valoarea de piață; 3. ghicește după carieră. Câte un tabel pe tip de informație, nu o bază pe joc.

## Unde găsești ce — citește doar ce-ți trebuie
`docs/` e sursa de adevăr. Fișierele sunt mari: **nu le citi întregi.**

| Ai nevoie de | Citește |
|---|---|
| unde suntem, ce urmează | `docs/ETAPE.md`: liniile 1–21 (regula + termenele) și doar secțiunea etapei curente (`grep -n "^## Etapa" docs/ETAPE.md`, apoi citește de la linia ei) |
| de ce am ales ceva | `docs/DECIZII.md`: `grep -n` după subiect, apoi doar secțiunea găsită; „## De decis" = întrebări deschise |
| ce fișier face ce, comenzi, mediu, Supabase | `docs/STRUCTURA.md` (când atingi cod, scripturi sau baza) |
| ce date dă fiecare sursă | `docs/SURSE-DATE.md` (doar la munca pe date) |

**Întreținere:** o decizie nouă → secțiune nouă în `DECIZII.md`; progres → bifă în `ETAPE.md`; fișier nou → un rând în `STRUCTURA.md`. Aici, în `CLAUDE.md`, intră doar ce trebuie știut în **fiecare** sesiune.

## Cum lucrăm — modul mixt
- **Date, SQL, schemă:** ciclul de învățare:
  1. explici conceptul (ce și de ce);
  2. Bogdan scrie cerința în cuvintele lui; îi spui ce lipsea;
  3. tu scrii codul și testele;
  4. Bogdan rulează și pune întrebări; tu îi pui 1–2 întrebări de verificare;
  5. review cu alt AI → Bogdan decide → el face commit-ul.
- **Interfață, login, deploy:** construiești tu, Bogdan testează și aprobă la fiecare etapă.
- Regula de aur la date: nu trecem mai departe până nu explică în 2–3 propoziții ce face codul.
- Înainte de fiecare etapă: scopul, pașii, cine ce face, cum știm că e gata.
- **Modelul:** planul unei etape se face pe Opus; implementarea planului scris, pe Sonnet, într-un chat nou. Dacă sesiunea e pe Opus și sarcina e execuție simplă, spune-i lui Bogdan într-un rând.

## Reguli
- **Poza aparține jucătorului, nu sezonului** (o singură poză pe jucător, în `players`). Ce se schimbă de la un sezon la altul (club, număr, post, tier) stă în `squad_entries`.
- **Fără poze de jucători și fără sigle pe site** (25 nov): inițiale, insigne proprii (`badge.js`, `league-marks.js`), cardul-bilet. Pozele revin doar pentru cluburile din `PORTRAIT_CLUBS` (`common.js`), cu acord scris. `tests/site.test.js` verifică.
- **Înainte de fiecare commit care schimbă site-ul:** `.venv\Scripts\python.exe scripts\build_version.py` (rescrie `version.json` și versiunea din `sw.js`; un fișier nou e prins singur). Altfel pică `tests/site.test.js`, iar jucătorii ar rămâne pe versiunea veche.
- Jucătorii se leagă **după ID-ul sursei**, niciodată doar după nume (numele diferă între surse: „H. Davies" vs „Harvey Davies").
- Date doar din surse care permit folosirea lor. **Nu facem noi scraping** (Transfermarkt, Sofascore etc.). Singura excepție, decisă pe 29 oct: setul public `transfermarkt-datasets` (Kaggle `davidcariboo/player-scores`, CC0), pentru valori de piață, transferuri și minute, cu sursa citată în README. Pozele nu se iau de acolo.
- **Tier-ul îl alege Bogdan** într-un Excel (o coloană cu listă: vedetă / titular / lot), precompletat cu o sugestie; importul validează fiecare rând și păstrează alegerile la actualizări.
- **Comentariile din cod** sunt în engleză și strict esențiale: explică de ce, nu ce; fără bannere și fără comentarii care repetă codul.
- Cheile API stau doar în `.env` (în `.gitignore`), niciodată în cod sau în commit-uri. În browser ajunge doar cheia publică (`anon`) de la Supabase; securitatea vine din politicile RLS.
- Limita API-Football (100 de cereri pe zi) e **comună cu alt proiect local al lui Bogdan** care folosește aceeași cheie.
- Testare locală: `.venv\Scripts\python.exe scripts\serve.py` → http://localhost:8765. Nu `python -m http.server` (browserul refolosește fișiere vechi).
- `C:\Users\BogdanPC\Desktop\Joc` e o copie veche (aug 2024) — nu e proiectul ăsta.
