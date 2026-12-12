from datetime import datetime, timezone
from sqlalchemy import create_engine, event, DateTime
from sqlalchemy.orm import DeclarativeBase, sessionmaker
from sqlalchemy.types import TypeDecorator
from .config import settings

def utcnow():
    return datetime.now(timezone.utc)

class UTCDateTime(TypeDecorator):
    impl = DateTime(timezone=True)
    cache_ok = True
    def load_dialect_impl(self, dialect):
        if dialect.name == "mysql":
            from sqlalchemy.dialects.mysql import DATETIME
            return dialect.type_descriptor(DATETIME(fsp=6))
        return dialect.type_descriptor(DateTime(timezone=True))
    def process_bind_param(self, value, dialect):
        if value is not None:
            return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
        return value
    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value

class Base(DeclarativeBase):
    pass

kwargs = {"pool_pre_ping": True}
if settings.database_url.startswith("sqlite"):
    kwargs["connect_args"] = {"check_same_thread": False}
elif settings.database_url.startswith("mysql"):
    kwargs.update(isolation_level="READ COMMITTED", pool_size=5, max_overflow=5, pool_recycle=900, connect_args={"init_command": "SET time_zone = '+00:00'"})
else:
    kwargs.update(pool_size=10, max_overflow=10, pool_recycle=900,
                  connect_args={"options": "-c timezone=UTC -c statement_timeout=15000 -c lock_timeout=5000"})
engine = create_engine(settings.database_url, **kwargs)
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def sqlite_fk(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

def get_db():
    with SessionLocal() as db:
        try:
            yield db
        except Exception:
            db.rollback()
            raise
