"""One-shot migrations and reference-data initialization under the owner role."""
import os
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from .config import settings, ROOT
from .db import engine, SessionLocal
from .cli import seed

def main():
    settings.validate()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    # The runtime role cannot change the schema, modify audit history, or alter migration state.
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("REVOKE UPDATE, DELETE, TRUNCATE ON audit_events FROM atlas_app"))
            conn.execute(text("REVOKE ALL ON alembic_version FROM atlas_app"))
    folder = Path("/geography")
    with SessionLocal() as db:
        seed(db, os.getenv("GEO_MODE", "full"), str(folder) if (folder / "manifest.json").exists() else None)
    print("Initialization completed. Create the first administrator using the bootstrap-admin command.")

if __name__ == "__main__":
    main()
