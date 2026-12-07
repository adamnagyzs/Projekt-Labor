# Telepítés és indítás

Egyetlen parancs viszi végig: friss gépen kb. 1–2 perc a kliensig (plusz a Docker-képek első
letöltése), utána minden indítás kb. 10 másodperc. Minden parancs a `codee` mappából fut. 2026.
október 5-én tiszta klónon, üres adatbázissal kipróbáltuk.

## 1. Ami kell hozzá (egyszer)

| Mi | Miért | Honnan |
|---|---|---|
| Git | a repó letöltéséhez | <https://git-scm.com> |
| uv | ez hozza a Python 3.12-t és minden csomagot, Pythont külön nem kell telepíteni | lent |
| Rancher Desktop | ebben fut a PostgreSQL | <https://rancherdesktop.io> |

Az uv telepítése (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

A Rancher Desktopban a **Preferences → Container Engine** legyen **dockerd (moby)**, különben a
`docker compose` parancs nem működik. Indításkor legyen bekapcsolva; az első indulása eltart egy
darabig, ezt érdemes előre megvárni.

## 2. Indítás egy paranccsal (első alkalommal is)

```bash
git clone https://github.com/adamnagyzs/Projekt-Labor.git
```

```bash
cd Projekt-Labor/codee
```

A két forrásfájlt (`261 lista_20260909.XLSX`, `262 lista_20260909.XLSX`, pontosan ezzel a névvel)
másold a `codee/source-data` mappába; ha nincs ilyen mappa, hozd létre. Ezek nincsenek a repóban,
és nem is kerülhetnek bele: az egyetem nem nyilvános adatai, a metaadatukban személynév van, és a
`.gitignore` minden xlsx-et kizár. A csapat privát tárolójából vagy a csapattól kapod meg őket. Ha máshol vannak,
a `.env`-ben a `SOURCE_XLSX_DIR` sorba írd a mappájukat.

```bash
uv run python scripts/start.py
```

Ennyi. A szkript sorban:

1. ha nincs `.env`, létrehozza a mintából (a meglévőt nem írja felül);
2. az `uv run` telepíti a Pythont és a csomagokat, ha még nincsenek meg;
3. elindítja a konténereket, és megvárja, hogy az adatbázis fogadjon (`docker compose up -d --wait`);
4. felépíti vagy frissíti a sémát (`alembic upgrade head`);
5. betölti az adatokat, **ha az adatbázis még üres** (kb. 30 mp; különben kiírja, hogy kihagyta);
6. elindítja a szervert, megvárja, hogy válaszoljon;
7. megnyitja a klienst. A kliens ablakának bezárásával a szerver is leáll.

Első alkalommal ezt kell látnod:

```text
Adatbázis indítása...
Adatbázis-séma...
Adatok...
Seed kész: 3620/3620 eszköz, 0 hibás sor, 763 tartozék a főeszközéhez kötve.
Szerver indítása...
Várom a szervert... kész.
Kliens indítása. Az ablak bezárásával minden leáll.
```

Ugyanezt csinálja a `Leltariv.exe`, ami dupla kattintással indul; ez nincs a repóban, de egy
paranccsal elkészül a `dist` mappába:

```bash
uv run --with pyinstaller pyinstaller --onefile --name Leltariv scripts/start.py
```

A bejelentkező ablakba:

| Mező | Érték |
|---|---|
| Szerver címe | `http://127.0.0.1:8000` (nem `localhost`, lásd a 6. pontot) |
| E-mail | `admin@leltariv.local`, `leltarozo@leltariv.local` vagy `olvaso@leltariv.local` |
| Jelszó | a `.env` `DEMO_USER_PASSWORD` sora, mindhárom felhasználónál ugyanaz |

A három felhasználót a seed hozza létre, a jelszavukat Argon2-hasítással tárolja. Ha az
adatbázis a 11–12. alkalom előttről való, a seed újrafuttatása kiegészíti a meglévő
felhasználókat e-mail-címmel és jelszóval.

Elgépelt jelszó után az ablak visszajön, újra lehet próbálni. A kliens megjegyzi a címet és az
e-mailt, a jelszót nem.

### A 11–12. funkciók kipróbálása

1. Belépés `olvaso@leltariv.local`-lal: az adatlapon nincs „Szerkesztés…” és „Állapot
   módosítása…” gomb, az Adminisztráció oldal nem látszik.
2. Belépés `admin@leltariv.local`-lal: Adminisztráció → Felhasználók → „Új felhasználó…”, majd
   a kijelölt felhasználó letiltása. A letiltott felhasználó nem tud belépni.
3. Egy eszköz adatlapja → „Szerkesztés…” → a darabszám átírása. Az Előzményekben megjelenik:
   „Darabszám: 1 → 2”.
4. A leltári riport: a böngészőben `http://127.0.0.1:8000/docs` → `GET /periods/{id}/report.xlsx`,
   vagy a kliens Riportok oldalán.

## 3. Kézzel, lépésenként

Csak akkor kell, ha egy lépést külön akarsz futtatni (például hibakereséskor). Ugyanaz, mint amit a
szkript csinál. A `.env`-et csak akkor másold, ha még nincs: a meglévőt felülírná.

```bash
uv sync --frozen
```

```bash
docker compose up -d --wait
```

```bash
uv run alembic upgrade head
```

```bash
uv run python scripts/seed.py
```

Szerver és kliens, két külön ablakban:

```bash
uv run uvicorn leltariv_server.main:app --host 127.0.0.1 --port 8000
```

```bash
uv run python -m leltariv_client.app
```

### A szerver konténerben (9–10. alkalomtól)

A szerver a `docker-compose.yml` `szerver` profiljában konténerként is fut. Ilyenkor a gépen csak
a kliens kell. Induláskor a konténer maga futtatja a migrációt; a seedet nem, mert ahhoz a két XLSX
kell, ami nincs a képben. Friss adatbázisba a seedet a gazdagépről kell lefuttatni (fent), vagy a
kliens **Adminisztráció** oldalán be kell importálni a két listát.

```bash
docker compose --profile szerver up -d --build
```

Ugyanazt a 8000-es portot használja, mint az indító (`Leltariv.exe`) helyben indított szervere,
ezért a kettő közül egyszerre csak egy fusson. A konténeres szerver leállítása:

```bash
docker compose --profile szerver stop server
```

A pillanatképek ilyenkor is a `codee/snapshots` mappába kerülnek. A profil a csak olvasható
pillanatkép-szervert (`server-snapshot`, 8001) is elindítja; leállítása:
`docker compose --profile szerver stop server server-snapshot`.

### Két adatbázis: primary és replika (11. alkalomtól)

Két adatbázis-konténer fut, a `db` és a `db-replica`. Egyszerre az egyik **primary** (írható), a
másik **hot standby**: streaming replicationnel, másodpercen belül követi a primaryt, és csak
olvasható. Az első induláskor a `db` lesz a primary, a replika tőle klónozza magát. A szerver
mindkettőt ismeri (`.env` → `DATABASE_URL`, két `host=`), és mindig az írhatóhoz kapcsolódik.

**Meglévő gépen egyszer:** a `.env` `DATABASE_URL`-jét írd át a `.env.example` szerinti, két
hostos alakra, a `connect_timeout=3`-mal együtt. A régi, egy hostos cím is működik, de átállás
után nem találja meg az új primaryt. A `connect_timeout` nélkül pedig a szerver átálláskor
percekig vár a leállított konténerre, mielőtt a másikat megpróbálná.

```bash
uv run python scripts/replika.py allapot
```

Kiírja, melyik a primary és melyik a standby, és mennyi a replikáció késése.

**Átállás (a primary kiesésének bemutatása):**

```bash
uv run python scripts/replika.py atallas
```

Leállítja a primaryt, és a standbyt előlépteti írhatóvá. A szerver a következő kérésnél már az
új primaryhez kapcsolódik; a `/health` válaszában a `database_role` mutatja, melyikhez.

**Visszaépítés:** átállás után a régi primary nem indul el újra írhatóként, mert akkor két írható
adatbázis lenne (a `docker/pg-start.sh` megakadályozza). Az indító és a `docker compose up` ilyenkor
hibát ad. Standbyként kell újraépíteni, a mostani primary másolataként:

```bash
uv run python scripts/replika.py ujraepit db
```

Ez a `db` adatkötetét **törli**, és a mostani primaryről klónozza újra; csak akkor fut le, ha a
társa primaryként él, és rákérdez. Utána a szerepek felcserélődnek (a `db-replica` a primary). Ez
így marad, a programot nem zavarja; ha mégis vissza akarod cserélni, `atallas`, majd
`ujraepit db-replica`.

**Amit ez nem tud:** mindkét konténer ugyanazon a gépen fut, tehát a gép kiesése ellen nem véd.
Az átállás kézi (automatikus átálláshoz Patroni vagy repmgr kellene). És a replika a rossz adat
ellen sem véd: egy hibás import azonnal a standbyra is átmegy. Arra való a pillanatkép-adatbázis.

### A rögzített pillanatkép-adatbázis

Az élő adatbázis mellett van egy `leltariv_snapshot` adatbázis is (ugyanabban a Postgresben, így a
replika azt is követi). Ez az élő állapot **rögzített másolata**, és csak két esetben változik:

- az **Adminisztráció** oldalon a **Pillanatkép rögzítése** gombra;
- **minden sikeres import előtt** magától, az import előtti állapottal. A hibás fájl nem írja felül.

Így egy új import után is megvan, mi volt előtte. A rögzített állapot a klienssel nézhető meg:
bejelentkezéskor a szerver címe legyen `http://127.0.0.1:8001`. Ez ugyanaz a szerver, a
pillanatkép-adatbázison, csak olvasható módban (`SNAPSHOT_VIEW=true`): az ablak címe és a fejléc
jelzi, és minden írási kísérletre 409-et ad. Az indító a 8001-est magától elindítja. Az olvasást
a standbyról kéri, ha az fut (`target_session_attrs=prefer-standby` a konténeres változatban).

A pillanatkép-fájlok (`codee/snapshots`) ettől függetlenül megmaradnak: azokból bármelyik korábbi
állapot visszatölthető, a pillanatkép-adatbázisban mindig csak a legutóbbi rögzítés van.

## 4. Címek és portok

| Cím | Mi |
|---|---|
| <http://127.0.0.1:8000/docs> | a szerver Swagger-felülete, itt minden végpont kipróbálható |
| <http://127.0.0.1:8000/health> | `"status": "ok"`, ha a szerver és az adatbázis is él; `database_role`: primaryhez vagy standbyhoz kapcsolódott |
| <http://127.0.0.1:8001> | a rögzített pillanatkép, csak olvasható (a kliens bejelentkező ablakába) |
| <http://127.0.0.1:5050> | pgAdmin; a primary host `leltariv-db`, a replika `leltariv-db-replica`, port `5432`, a jelszó a `.env` `POSTGRES_PASSWORD`-je |

A portok csak a saját gépről érhetők el (8000 szerver, 8001 pillanatkép-szerver, 5432 primary,
5433 replika, 5050 pgAdmin).

## 5. Tiszta adatbázis (például bemutató előtt)

Törli a beolvasásokat és mindent, majd újratölt; kb. 30 másodperc.

**A 7–8. alkalom után egyszer kötelező.** Az új migráció a régi adatbázison is lefut, de a seed
a már betöltött eszközökhöz nem nyúl, így azok a régi, megnevezésenkénti típusokat tartják meg
(ezernél több „típust" a tíz kategória helyett). A friss betöltés után a seed kiírja a
típusonkénti tételszámot.

```bash
uv run alembic downgrade base
```

```bash
uv run alembic upgrade head
```

```bash
uv run python scripts/seed.py
```

**A 9–10. alkalom után** nem kell újratölteni: a migráció a meglévő adatbázison lefut, minden
eszköz `Aktív` állapotot kap. A korábban mentett pillanatképek viszont a régi sémához készültek,
ezért a visszatöltés ezeket elutasítja. Az új séma után ments új pillanatképet.

A CI-vel azonos ellenőrzések, commit előtt:

```bash
uv run ruff format --check . && uv run ruff check . && uv run pyright && uv run pytest
```

Az adatbázisos tesztek (`tests/test_db_rules.py`) helyben kimaradnak, mert a `.env`
`DATABASE_URL`-je a fejlesztői adatbázis, abba teszt nem írhat. Ha futtatni akarod őket, adj meg
egy eldobható, migrált adatbázist a `TEST_DATABASE_URL`-ben. A tesztek tranzakcióban futnak, és a
végén mindent visszagörgetnek.

## 6. Ha valami nem megy

| Amit látsz | Ok | Teendő |
|---|---|---|
| `docker`: nem található, vagy „cannot connect to the Docker API” | a Rancher Desktop nem fut, vagy containerd a motor | indítsd el; Preferences → Container Engine → dockerd (moby) |
| „timed out dialing Hyper-V socket”, a Rancher nem jön fel | a háttérben a Kubernetes is indul, és elakad; nekünk nem kell | Rancher kilépés (tálca → Quit), `wsl --shutdown`, majd Preferences → Kubernetes → kikapcsolás, vagy `rdctl start --kubernetes.enabled=false`. Az `rdctl start` nem tér vissza, amíg a Rancher fut: ne állítsd le, mert a Rancher is leáll vele |
| `Hiányzó forrásfájl: …` / „Az adatok betöltése nem sikerült” | nincs meg a két XLSX | 2. pont, a `source-data` mappa vagy a `SOURCE_XLSX_DIR` |
| „Az adatbázis már be van töltve …, a seed kihagyva.” | már van adat | ez a helyes; újratöltés: az 5. pont |
| a seed nem találja az XLSX-et, pedig korábban ment | a `.env`-et felülírta a minta (`cp .env.example .env`) | írd vissza a `SOURCE_XLSX_DIR`-t, vagy tedd a fájlokat a `source-data` mappába |
| a szerver első kérése, vagy a seed eleje percekig áll | a `.env` `DATABASE_URL`-jében `localhost` van | írd át `127.0.0.1`-re (Windowson a localhost előbb IPv6-on próbál) |
| a kliensben minden kérés kb. 2 másodperc | a bejelentkezésnél `localhost` a szerver címe | írd át `http://127.0.0.1:8000`-ra; megmarad |
| „Érvénytelen vagy lejárt token.” | a belépés 1 óráig érvényes | zárd be a klienst és lépj be újra |
| „Hibás e-mail-cím vagy jelszó.”, pedig a `.env` jelszavát írtad | az adatbázis a 11–12. alkalom előttről való, a felhasználóknak még nincs jelszava | `uv run python scripts/seed.py` (az indító magától is lefuttatja) |
| „A felhasználó le van tiltva.” | egy rendszergazda letiltotta | Adminisztráció → Felhasználók → Engedélyezés, rendszergazdaként |
| „Ehhez nincs jogosultságod.” | a szerepkör nem engedi a műveletet | a README táblázata szerint másik felhasználóval |
| „A szerver nem érhető el, fut az indító?” | a szerver nem fut, vagy rossz a cím | indítsd el az indítót; a cím `http://127.0.0.1:8000` |
| „A szerver nem válaszolt időben”, vagy a 8000-es port foglalt | egy korábbi szerver még fut | lent |
| a pgAdmin konténer újraindul körbe | `.local` végű `PGADMIN_EMAIL` | maradjon a mintabeli `admin@leltariv.hu` |
| az 5432-es port foglalt | fut egy helyi PostgreSQL | a `.env`-ben `POSTGRES_PORT` és a `DATABASE_URL` portja legyen ugyanaz a szabad port |
| `leltariv-db` újraindul körbe, a naplóban „már primary, ez a konténer nem indulhat el írhatóként” | átállás után a replika a primary | `uv run python scripts/replika.py ujraepit db` (3. pont, Két adatbázis) |
| a 8001-es címen bejelentkezve „Még nincs rögzített pillanatkép” | még nem volt rögzítés és import | az élőben (8000) Adminisztráció → Pillanatkép rögzítése |

A 8000-es portot foglaló folyamat leállítása (PowerShell):

```powershell
Get-NetTCPConnection -LocalPort 8000 -State Listen | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```

## 7. Később: a Supabase-stack (a futtatáshoz nem kell)

A dolgozat 10.2 fejezete a Supabase-stacket írja le infrastruktúraként (db, kong, meta, studio,
auth, storage). A prototípus a sima Postgresen indult, mert az azonnal futott; a stack ráépül, a
séma és a seed változatlan marad. Az átállás annyi, hogy a `DATABASE_URL` a Supabase `db`
szolgáltatására mutat. A belépés marad a mi szerverünknél (`app_user`, Argon2).

**Ez nem a bemutató előtti feladat.** A hivatalos telepítés kulcsgeneráló szkripteket futtat és
tíznél több konténert indít; erre akkor kerül sor, amikor van rá egy nyugodt délután.

A leírás: <https://supabase.com/docs/guides/self-hosting/docker>

### A telepítés

A `.sh` szkriptek miatt ezt **Git Bashban** futtasd, ne PowerShellben. A verziót érdemes tagre
fixálni, mert a `main` ágon a compose hetente változik:

```bash
git clone --depth 1 --branch self-hosted/v0.8.1 https://github.com/supabase/supabase supabase-src
```

```bash
mkdir -p supabase && cp -rf supabase-src/docker/. supabase/
```

```bash
cd supabase && cp .env.example .env
```

A titkokat **nem kézzel írjuk be**, hanem generáljuk — a leírás kifejezetten figyelmeztet, hogy a
`.env.example` alapértékeit soha ne hagyjuk bent:

```bash
sh utils/generate-keys.sh
```

```bash
sh utils/add-new-auth-keys.sh
```

Ez állítja elő a `JWT_SECRET`-et, a `SUPABASE_PUBLISHABLE_KEY`-t és a `SUPABASE_SECRET_KEY`-t,
valamint a többi kötelező kulcsot (`SECRET_KEY_BASE`, `VAULT_ENC_KEY` — pontosan 32 karakter,
`REALTIME_DB_ENC_KEY` — pontosan 16, `PG_META_CRYPTO_KEY`).

### Amit a `.env`-ben át kell állítani

A Supabase mindent a Kongon keresztül szolgál ki, és **gyárilag a 8000-es porton** — ott viszont a
FastAPI van. Ezért:

```
KONG_HTTP_PORT=8100
KONG_HTTPS_PORT=8143
SUPABASE_PUBLIC_URL=http://localhost:8100
API_EXTERNAL_URL=http://localhost:8100/auth/v1
SITE_URL=http://localhost:8100
DASHBOARD_USERNAME=leltariv
DASHBOARD_PASSWORD=...          # tartalmazzon legalább egy betűt, különben a Studio nem engedi be
POSTGRES_PASSWORD=...
```

### Indítás

```bash
docker compose pull
```

```bash
docker compose up -d --wait
```

A Studio ezután a `http://localhost:8100` címen van, basic authtal (a `DASHBOARD_*` párral). A
REST, az Auth és a Storage ugyanazon a porton, `/rest/v1/`, `/auth/v1/`, `/storage/v1/` alatt.

### Mit lehet kivenni

A leírás négy szolgáltatást nevez meg elhagyhatóként: **Realtime, Storage, imgproxy, Edge
Runtime**. Amíg nincs eszközfotó, a Storage és az imgproxy is mehet — ezzel jelentősen csökken a
memóriaigény.

**A PostgREST-et viszont hagyd bent.** A Studio tábla- és SQL-szerkesztője azon keresztül dolgozik,
tehát ha kiveszed, a Studio felét elveszíted. Ez nem mond ellent az architektúránknak: az állításunk
nem az, hogy a PostgREST nem létezik, hanem hogy **a kliens nem hívja** — a Kong és a PostgREST a
konténerhálózaton belül marad, a kliens gépéről nem érhető el. A dolgozat 10.3 fejezete pontosan ezt
írja; a 10.2 táblájában a `rest` sorát viszont „nem használjuk"-ról „csak a Studio használja
belülről"-re kell javítani.

### Átállás a mi alkalmazásunkban

Egy sor a `codee/.env`-ben:

```
DATABASE_URL=postgresql+psycopg://postgres:<supabase_postgres_password>@127.0.0.1:5432/postgres
```

A séma és a seed változatlan marad, mert mindkét fázisban ugyanaz a PostgreSQL.

> A `supabase/.env` **valódi titkokat tartalmaz** a generálás után. A gyökér `.gitignore` minden
> `.env`-et kizár, de érdemes ellenőrizni, hogy tényleg nem jelenik-e meg a `git status`-ban.

### Portkiosztás a 2. fázisban

A Supabase gyárilag a **8000-es portra teszi a Kongot**, ami ütközne a FastAPI-val. Ezért a
`.env`-ben `KONG_HTTP_PORT=8100`.

| Port | Mi |
|---|---|
| 8000 | FastAPI |
| 8100 | Kong (Supabase átjáró) |
| 3000 | Supabase Studio |
| 5432 | PostgreSQL |

Ellenőrizni kell, hogy nem fut-e valakinek helyi Postgresa az 5432-n.
