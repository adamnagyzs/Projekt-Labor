import os
from collections.abc import Generator

from dotenv import load_dotenv
from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from leltariv_infrastructure.db.snapshot_db import viewer_url

load_dotenv()

# Fejlesztoi alapertelmezes: pontosan az, amit a docker-compose.yml elindit.
# A .env felulirja, es a szerver eles inditasakor mindig onnan jon.
#
# Miert nem os.environ["DATABASE_URL"]: azt importalaskor olvasnank ki, tehat minden
# import adatbazis-konfiguraciot kovetelne. A CI-ban nincs .env, ezert a teszteket mar
# a begyujtesnel eldobta egy KeyError-ral. A create_engine egyebkent nem kapcsolodik,
# csak leirja, hova kellene - a kapcsolat az elso lekerdezesnel jon letre.
DEFAULT_DATABASE_URL = "postgresql+psycopg://postgres:leltar2026@127.0.0.1:5432/leltariv"

#: az élő adatbázis; a pillanatkép-adatbázis címe is ebből jön (snapshot_db.snapshot_url)
LIVE_DATABASE_URL = os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)

#: SNAPSHOT_VIEW=true: ez a szerverpéldány a rögzített pillanatkép-adatbázist mutatja, csak
#: olvashatóan. Nem a program tiltja az írást, hanem minden kapcsolat csak olvasható
#: tranzakcióval indul: amit a Postgres is elutasít, azt egy elfelejtett végpont sem kerüli meg.
READ_ONLY = os.environ.get("SNAPSHOT_VIEW", "").lower() in ("1", "true", "igen")

DATABASE_URL = viewer_url(LIVE_DATABASE_URL) if READ_ONLY else make_url(LIVE_DATABASE_URL)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"options": "-c default_transaction_read_only=on"} if READ_ONLY else {},
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


def get_db_session() -> Generator[Session, None, None]:
    """FastAPI-függőség: kérésenként egy adatbázis session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
