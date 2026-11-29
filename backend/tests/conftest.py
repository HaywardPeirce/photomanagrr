import os
import tempfile

# Before anything imports app.config: never read backend/.env, which on a
# dev machine registers real library folders as roots.
os.environ["PHOTOMANAGRR_IGNORE_DOTENV"] = "1"
_tmp_dir = tempfile.mkdtemp()
os.environ.setdefault("DATABASE_PATH", os.path.join(_tmp_dir, "test.sqlite"))
os.environ.setdefault("FAMILY_MEDIA_CONTAINER_PATH", os.path.join(_tmp_dir, "media"))

import pytest
from fastapi.testclient import TestClient

from alembic import command
from app.db.base import Base
from app.db.migrate import get_alembic_config
from app.db.session import engine
from app.main import app


@pytest.fixture(autouse=True)
def _reset_db():
    # create_all() is far faster than running every migration per test; we
    # then stamp the DB as already at head so the app's own startup
    # migration (see app.db.migrate.run_migrations, invoked via the lifespan
    # below) sees a consistent state and no-ops instead of trying to
    # re-create tables that already exist.
    Base.metadata.create_all(bind=engine)
    command.stamp(get_alembic_config(), "head")
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
