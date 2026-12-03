import os
import sys
from pathlib import Path

# Set here, not via prepend_sys_path in alembic.ini: Alembic splits that value
# on spaces, and the project path contains one.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import context
from app.core.config import get_settings
from app.models import Base
from sqlalchemy import create_engine

target_metadata = Base.metadata


def run_migrations() -> None:
    # ALEMBIC_DATABASE_URL lets tests migrate the test database.
    url = os.environ.get("ALEMBIC_DATABASE_URL") or get_settings().database_url
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
