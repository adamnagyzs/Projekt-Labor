#!/bin/sh
# Közös indító a két adatbázis-konténerhez (db és db-replica), a kép saját indítója elé.
#
# Két dolgot tesz, mielőtt átadja a vezérlést a docker-entrypoint.sh-nak:
#
# 1. Üres adatkönyvtárnál, ha a társ (PEER_HOST) primaryként fut, onnan klónoz:
#    pg_basebackup -R, tehát ez a konténer standby lesz, és folyamatosan követi a társat.
#    Ha a társ nem fut, a kép a megszokott módon új, üres primaryt hoz létre.
# 2. Kerítés: ha ez a konténer primaryként indulna, de a társ már primary (mert átállás
#    után ő lett az), nem indul el. Különben két írható adatbázis lenne, és a szerver
#    az elsőt választaná, a régit. Ilyenkor: uv run python scripts/replika.py ujraepit <név>
set -eu

PGDATA="${PGDATA:-/var/lib/postgresql/data}"
export PGPASSWORD="$POSTGRES_PASSWORD"

peer_is_primary() {
    [ -n "${PEER_HOST:-}" ] || return 1
    pg_isready -h "$PEER_HOST" -q || return 1
    [ "$(psql -h "$PEER_HOST" -U "$POSTGRES_USER" -d postgres -Atc 'SELECT NOT pg_is_in_recovery()')" = "t" ]
}

if [ ! -s "$PGDATA/PG_VERSION" ]; then
    # A társ indulására legfeljebb PEER_WAIT * 2 másodpercet várunk.
    tries="${PEER_WAIT:-0}"
    while [ "$tries" -gt 0 ] && ! peer_is_primary; do
        tries=$((tries - 1))
        sleep 2
    done
    if peer_is_primary; then
        echo "Üres adatkönyvtár: másolat a(z) $PEER_HOST primaryről, standby módban."
        mkdir -p "$PGDATA"
        chown postgres:postgres "$PGDATA"
        chmod 700 "$PGDATA"
        gosu postgres pg_basebackup -h "$PEER_HOST" -U "$POSTGRES_USER" -D "$PGDATA" \
            -R -X stream -c fast
    fi
elif [ ! -f "$PGDATA/standby.signal" ] && peer_is_primary; then
    echo "HIBA: a(z) $PEER_HOST már primary, ez a konténer nem indulhat el írhatóként." >&2
    echo "Építsd újra standbynak: uv run python scripts/replika.py ujraepit $(hostname)" >&2
    exit 1
fi

exec docker-entrypoint.sh "$@"
