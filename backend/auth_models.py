import os
from dotenv import load_dotenv
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.engine import URL
from werkzeug.security import generate_password_hash, check_password_hash

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

sql_db = SQLAlchemy()


def build_sqlalchemy_uri():
    """Build PostgreSQL SQLAlchemy URI from environment variables without hardcoding credentials."""
    database_url = os.getenv('DATABASE_URL')
    if database_url:
        if database_url.startswith('postgres://'):
            database_url = database_url.replace('postgres://', 'postgresql+psycopg2://', 1)
        elif database_url.startswith('postgresql://') and '+psycopg2' not in database_url:
            database_url = database_url.replace('postgresql://', 'postgresql+psycopg2://', 1)
        return database_url

    host = os.getenv('PGHOST', 'localhost')
    port = int(os.getenv('PGPORT', '5432'))
    database = os.getenv('PGDATABASE', 'krushiconnect')
    username = os.getenv('PGUSER', 'postgres')
    password = os.getenv('PGPASSWORD', '')

    return URL.create(
        drivername='postgresql+psycopg2',
        username=username,
        password=password,
        host=host,
        port=port,
        database=database,
    )


class User(sql_db.Model):
    """Registered user account stored in PostgreSQL."""
    __tablename__ = 'users'

    id = sql_db.Column(sql_db.Integer, primary_key=True, autoincrement=True)
    name = sql_db.Column(sql_db.String(120), nullable=False)
    email = sql_db.Column(sql_db.String(255), unique=True, nullable=False, index=True)
    password_hash = sql_db.Column(sql_db.String(255), nullable=False)
    created_at = sql_db.Column(
        sql_db.DateTime(timezone=True),
        nullable=False,
        server_default=sql_db.func.now(),
    )

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def to_dict(self) -> dict:
        return {
            'id': self.id,
            'uid': str(self.id),
            'name': self.name,
            'email': self.email,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class RevokedToken(sql_db.Model):
    """Blocklist of JWT IDs invalidated via logout."""
    __tablename__ = 'revoked_tokens'

    id = sql_db.Column(sql_db.Integer, primary_key=True, autoincrement=True)
    jti = sql_db.Column(sql_db.String(64), unique=True, nullable=False, index=True)
    expires_at = sql_db.Column(sql_db.DateTime(timezone=True), nullable=True)
    revoked_at = sql_db.Column(
        sql_db.DateTime(timezone=True),
        nullable=False,
        server_default=sql_db.func.now(),
    )
