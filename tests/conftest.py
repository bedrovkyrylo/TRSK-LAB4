import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg2://expense:expense@localhost:5433/expense_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault(
    "JWT_SECRET_KEY", "test-secret-key-0123456789abcdef0123456789"
)

MIGRATIONS_DIR = str(Path(__file__).resolve().parent.parent / "migrations")
PASSWORD = "StrongPass123"


def ensure_database(url):
    target = make_url(url)
    engine = create_engine(
        target.set(database="postgres"), isolation_level="AUTOCOMMIT"
    )
    with engine.connect() as connection:
        exists = connection.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": target.database},
        ).scalar()
        if not exists:
            connection.execute(text(f'CREATE DATABASE "{target.database}"'))
    engine.dispose()


@pytest.fixture(scope="session")
def flask_app():
    from flask_migrate import upgrade

    from app.models import db
    from app.views import app as application

    ensure_database(TEST_DATABASE_URL)
    application.config["TESTING"] = True
    with application.app_context():
        db.drop_all()
        db.session.execute(text("DROP TABLE IF EXISTS alembic_version"))
        db.session.commit()
        upgrade(directory=MIGRATIONS_DIR)
    return application


@pytest.fixture(autouse=True)
def clean_tables(flask_app):
    from app.models import db

    with flask_app.app_context():
        db.session.execute(
            text("TRUNCATE users, categories, records RESTART IDENTITY CASCADE")
        )
        db.session.commit()


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture(scope="session")
def password():
    return PASSWORD


@pytest.fixture(scope="session")
def password_hash():
    from app.auth import hash_password

    return hash_password(PASSWORD)


@pytest.fixture
def create_user(flask_app, password_hash):
    from flask_jwt_extended import create_access_token

    from app.models import UserModel, db

    def factory(name, role="user"):
        with flask_app.app_context():
            user = UserModel(name=name, password_hash=password_hash, role=role)
            db.session.add(user)
            db.session.commit()
            user_id = user.id
            token = create_access_token(
                identity=str(user_id), additional_claims={"roles": [role]}
            )
        return {
            "id": user_id,
            "name": name,
            "headers": {"Authorization": f"Bearer {token}"},
        }

    return factory


@pytest.fixture
def admin(create_user):
    return create_user("admin", "admin")


@pytest.fixture
def auditor(create_user):
    return create_user("boris", "auditor")


@pytest.fixture
def ivan(create_user):
    return create_user("ivan")


@pytest.fixture
def olena(create_user):
    return create_user("olena")
