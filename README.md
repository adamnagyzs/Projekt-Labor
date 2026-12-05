# Projekt-Labor

Egyetemi eszközleltározó kliens–szerver rendszer. A leltározó a terepen vonalkódot olvas be egy asztali alkalmazásban, a rendszer pedig a beolvasásokat egy bővítés-alapú naplóba rögzíti, és ebből számolja ki a leltári eltéréseket.

## Csapat
* **Dani:** Szerver, Adatbázis
* **Ádám:** Kliens (PySide6), CI, Repository
* **Sanyi:** Projektvezetés, Architektúra, Kliens-szerver szerződések

## Technológiai Stack
* **Backend:** Python 3.12, FastAPI, Pydantic v2, PostgreSQL (Supabase)
* **Frontend:** Python 3.12, PySide6 (Qt 6)
* **Eszközök:** uv, ruff, pyright, pytest, Docker

## Futtatási útmutató
Kell hozzá: Git, [uv](https://docs.astral.sh/uv/) és futó Rancher Desktop (dockerd motorral). Pythont nem kell külön telepíteni, az uv hozza.

1. Klónozd a repót, és lépj a `codee` mappába:
   ```
   git clone https://github.com/adamnagyzs/Projekt-Labor.git
   cd Projekt-Labor/codee
   ```
2. Tedd a két forrásfájlt (`261 lista_20260909.XLSX`, `262 lista_20260909.XLSX`) a `codee/source-data` mappába. Ezek **nincsenek a repóban és nem is kerülhetnek bele**: az egyetem nem nyilvános adatai, és a metaadatukban személynév van. A csapat privát tárolójából vagy közvetlenül a csapattól kapod meg őket.
3. Indítsd el:
   ```
   uv run python scripts/start.py
   ```

Ez az egy parancs mindent elvégez: beállítások (`.env`, ha még nincs), Python és csomagok, adatbázis, séma, adatok betöltése (csak ha még üres), szerver és kliens. Első alkalommal kb. 1–2 perc, utána kb. 10 másodperc. A kliens bezárásával a szerver is leáll.

Belépés: szerver címe `http://127.0.0.1:8000`, a jelszó a `.env` `DEMO_USER_PASSWORD` sora. Három demófelhasználó van, mindhárom ugyanazzal a jelszóval:

| E-mail | Szerepkör | Mit tehet |
|---|---|---|
| `admin@leltariv.local` | Rendszergazda | mindent: import, időszak, eszköz felvétele és módosítása, felhasználók |
| `leltarozo@leltariv.local` | Leltározó | beolvasás és visszavonás, állapotváltás, helyiség, címke |
| `olvaso@leltariv.local` | Olvasó | csak olvasás: lista, adatlap, összehasonlítás, riport, export |

## A 11–12. alkalom funkciói

A belépés az adatbázisból megy, a jelszó Argon2-hasítással tárolódik. Felhasználót nem törlünk, csak letiltunk. A szerver minden író végponton ellenőrzi a jogosultságot (hiányzó jognál 403), a kliens el sem mutatja a nem engedett gombot. Új eszköz kézzel is felvehető, az adatlapon szerkeszthető. Minden módosítás bekerül egy csak bővíthető naplóba, így a lezárt időszak összehasonlítása és riportja később sem változik. Az Áttekintés körzetenként mutatja a készültséget. A leltári riport hét munkalapos Excel-fájl, ugyanabból a számításból, mint az Összehasonlítás oldal.

A részletek, a kézi lépések és a hibaelhárítás: [codee/SETUP.md](codee/SETUP.md).
