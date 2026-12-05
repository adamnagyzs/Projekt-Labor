"""A két adatbázis-konténer (db és db-replica) kezelése: állapot, átállás, visszaépítés.

    uv run python scripts/replika.py allapot          ki a primary, ki a standby, mennyi a késés
    uv run python scripts/replika.py atallas          a primary leáll, a standby lesz az írható
    uv run python scripts/replika.py ujraepit <név>   <név> törlődik, és standbyként újraklónozódik

Átállás után a régi primary nem indul el újra írhatóként (a docker/pg-start.sh nem engedi),
amíg az `ujraepit` standbynak nem klónozza a mostani primaryről. A szerepek így felcserélődnek;
a szervert ez nem zavarja, mert mindig az írhatóhoz kapcsolódik.

A Docker parancsait hívja, a compose projekt neve alapból `leltariv` (LELTARIV_PROJECT).
"""

import os
import subprocess
import sys

PROJECT = os.environ.get("LELTARIV_PROJECT", "leltariv")
#: compose-szolgáltatás → adatkötet neve a compose fájlban
SERVICES = {"db": "db-data", "db-replica": "db-replica-data"}
USER = os.environ.get("POSTGRES_USER", "postgres")


def container(service: str) -> str:
    return f"{PROJECT}-{service}"


def sql(service: str, query: str) -> str | None:
    """Egy lekérdezés eredménye a konténerben, vagy None, ha a konténer nem fut / nem válaszol."""
    result = subprocess.run(
        ["docker", "exec", container(service), "psql", "-U", USER, "-d", "postgres", "-Atc", query],
        capture_output=True,
        encoding="utf-8",  # a psql a konténerben UTF-8-at ír, nem a Windows kódlapját
    )
    return result.stdout.strip() if result.returncode == 0 else None


def role(service: str) -> str:
    """'primary', 'standby' vagy 'nem fut'."""
    answer = sql(service, "SELECT pg_is_in_recovery()")
    if answer is None:
        return "nem fut"
    return "standby" if answer == "t" else "primary"


def roles() -> dict[str, str]:
    return {service: role(service) for service in SERVICES}


def allapot() -> None:
    current = roles()
    for service, state in current.items():
        print(f"{service:12} {state}")
    primaries = [s for s, state in current.items() if state == "primary"]
    if len(primaries) > 1:
        print("\nFIGYELEM: két primary fut. Az egyiket építsd újra: replika.py ujraepit <név>")
        return
    if primaries:
        lag = sql(
            primaries[0],
            "SELECT client_addr || ' ' || state || ', késés: ' || coalesce(replay_lag::text, '0')"
            " FROM pg_stat_replication",
        )
        print(f"\nReplikáció a(z) {primaries[0]} felől: {lag or 'nincs csatlakozott standby'}")
        standby = next((s for s, state in current.items() if state == "standby"), None)
        if not lag and standby is not None:
            # A standby fut, de nem kapcsolódik: legtöbbször túl sokáig állt, és a primary
            # közben eldobta a hiányzó WAL-t (wal_keep_size). Ebből nem jön vissza magától.
            print(
                f"FIGYELEM: a(z) {standby} fut, de nem követi a primaryt. Ha a naplójában "
                "„has already been removed” áll, túl sokáig állt; építsd újra:\n"
                f"  uv run python scripts/replika.py ujraepit {standby}"
            )


def atallas() -> None:
    current = roles()
    standby = next((s for s, state in current.items() if state == "standby"), None)
    primary = next((s for s, state in current.items() if state == "primary"), None)
    if standby is None:
        sys.exit("Nincs futó standby, amire át lehetne állni.")
    if primary is not None:
        print(f"A(z) {primary} leállítása (a leállás szimulálása)...")
        subprocess.run(["docker", "stop", container(primary)], check=True, capture_output=True)
    print(f"A(z) {standby} előléptetése primaryvé...")
    if sql(standby, "SELECT pg_promote(wait => true)") != "t":
        sys.exit("Az előléptetés nem sikerült; nézd meg: docker logs " + container(standby))
    print(f"Kész: a(z) {standby} az írható adatbázis. A szerver a következő kérésnél átkapcsol.")
    if primary is not None:
        print(f"A(z) {primary} visszahozása standbyként: replika.py ujraepit {primary}")


def ujraepit(service: str) -> None:
    if service not in SERVICES:
        sys.exit(f"Ismeretlen név: {service}. Választható: {', '.join(SERVICES)}")
    peer = next(s for s in SERVICES if s != service)
    if role(peer) != "primary":
        sys.exit(
            f"A(z) {peer} nem fut primaryként, így nincs honnan klónozni. "
            f"A(z) {service} adatát nem törlöm."
        )
    answer = input(
        f"A(z) {service} adatköteje TÖRLŐDIK, és a(z) {peer} másolataként épül újra. Mehet? [i/N] "
    )
    if answer.strip().lower() not in ("i", "igen"):
        sys.exit("Megszakítva, semmi nem változott.")
    subprocess.run(["docker", "compose", "rm", "-sf", service], check=True)
    subprocess.run(["docker", "volume", "rm", f"{PROJECT}_{SERVICES[service]}"], check=True)
    subprocess.run(["docker", "compose", "up", "-d", "--wait", service], check=True)
    print()
    allapot()


def main() -> None:
    commands = {"allapot": allapot, "atallas": atallas}
    if len(sys.argv) == 2 and sys.argv[1] in commands:
        commands[sys.argv[1]]()
    elif len(sys.argv) == 3 and sys.argv[1] == "ujraepit":
        ujraepit(sys.argv[2])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    # Csövön vagy fájlba irányítva a Windows a régi kódlapot használná, és az ékezetek
    # összekeverednének; a konzolablakban ez nem változtat semmit.
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    main()
