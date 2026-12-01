import argparse
import logging
import time
from sqlalchemy import text
from .config import get_settings
from .database import session_factory
from .orchestrator import Orchestrator, claim_next


def main():
    parser = argparse.ArgumentParser(description='Process durable Paper2Lab diagram jobs')
    parser.add_argument('--once', action='store_true', help='Process at most one queued job and exit')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(message)s')
    settings = get_settings()
    factory = session_factory(settings.database_url)
    # Fail explicitly before polling if migrations have not been applied.
    with factory() as db:
        db.execute(text('SELECT version_num FROM alembic_version'))
    orchestrator = Orchestrator(factory, settings)
    try:
        while True:
            id = claim_next(factory)
            if id:
                orchestrator.run_claimed(id)
            if args.once:
                return
            if not id:
                time.sleep(1)
    except KeyboardInterrupt:
        return


if __name__ == '__main__':
    main()
