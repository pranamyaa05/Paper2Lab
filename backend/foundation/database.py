from functools import lru_cache
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


@lru_cache(maxsize=4)
def session_factory(url: str):
    sqlite = url.startswith('sqlite')
    database = make_url(url).database
    if sqlite and database and database != ':memory:':
        Path(database).resolve().parent.mkdir(parents=True, exist_ok=True)
    options = {'connect_args': {'check_same_thread': False, 'timeout': 10}} if sqlite else {'connect_args': {'connect_timeout': 5}}
    engine = create_engine(url, pool_pre_ping=True, **options)
    if sqlite:
        @event.listens_for(engine, 'connect')
        def foreign_keys(connection, _):
            connection.execute('PRAGMA foreign_keys=ON')
    return sessionmaker(engine, expire_on_commit=False)
