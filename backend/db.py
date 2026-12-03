import os
import uuid
import time
from contextlib import contextmanager
from dotenv import load_dotenv
from psycopg2.pool import ThreadedConnectionPool
from psycopg2.extras import RealDictCursor, Json

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        dsn = os.getenv('DATABASE_URL')
        if dsn:
            _pool = ThreadedConnectionPool(1, 10, dsn=dsn)
        else:
            _pool = ThreadedConnectionPool(
                1,
                10,
                host=os.getenv('PGHOST', 'localhost'),
                port=int(os.getenv('PGPORT', '5432')),
                dbname=os.getenv('PGDATABASE', 'krushiconnect'),
                user=os.getenv('PGUSER', 'postgres'),
                password=os.getenv('PGPASSWORD', ''),
            )
    return _pool


@contextmanager
def get_conn():
    """Yield a pooled PostgreSQL connection and commit/rollback cleanly."""
    pool = _get_pool()
    conn = pool.getconn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def init_db():
    """Create application tables in PostgreSQL if they do not exist."""
    ddl = """
    CREATE TABLE IF NOT EXISTS prediction_history (
        id               SERIAL PRIMARY KEY,
        prediction_type  TEXT NOT NULL,
        request_payload  JSONB NOT NULL,
        response_payload JSONB NOT NULL,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS marketplace_listings (
        id            TEXT PRIMARY KEY,
        type          TEXT NOT NULL,
        name          TEXT NOT NULL,
        phone         TEXT NOT NULL,
        crop          TEXT NOT NULL,
        quantity      DOUBLE PRECISION NOT NULL,
        unit          TEXT NOT NULL,
        price         DOUBLE PRECISION NOT NULL,
        state         TEXT NOT NULL,
        harvest_month TEXT,
        description   TEXT,
        organic       BOOLEAN NOT NULL DEFAULT FALSE,
        certified     BOOLEAN NOT NULL DEFAULT FALSE,
        urgent        BOOLEAN NOT NULL DEFAULT FALSE,
        owner_uid     TEXT,
        owner_name    TEXT,
        owner_email   TEXT,
        owner_photo   TEXT,
        created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS coop_groups (
        id             TEXT PRIMARY KEY,
        input_type     TEXT NOT NULL,
        target_qty     INTEGER NOT NULL,
        current_qty    INTEGER NOT NULL DEFAULT 0,
        price_per_unit DOUBLE PRECISION NOT NULL,
        state          TEXT NOT NULL,
        deadline       TEXT NOT NULL,
        description    TEXT,
        status         TEXT NOT NULL DEFAULT 'open',
        members        JSONB NOT NULL DEFAULT '[]'::jsonb,
        creator_uid    TEXT,
        creator_name   TEXT,
        creator_phone  TEXT,
        creator_photo  TEXT,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    CREATE TABLE IF NOT EXISTS farm_profiles (
        id              TEXT PRIMARY KEY,
        name            TEXT NOT NULL,
        location        TEXT DEFAULT '',
        state           TEXT NOT NULL DEFAULT 'Gujarat',
        area_hectare    DOUBLE PRECISION NOT NULL DEFAULT 1,
        soil_type       TEXT NOT NULL DEFAULT 'loamy',
        primary_crop    TEXT NOT NULL DEFAULT 'Wheat',
        seed_variety    TEXT NOT NULL DEFAULT 'Local',
        fertilizer_used TEXT NOT NULL DEFAULT 'NPK',
        rainfall_mm     DOUBLE PRECISION NOT NULL DEFAULT 500,
        temperature_c   DOUBLE PRECISION NOT NULL DEFAULT 25,
        season          TEXT NOT NULL DEFAULT 'Kharif',
        notes           TEXT DEFAULT '',
        starred         BOOLEAN NOT NULL DEFAULT FALSE,
        created_at      BIGINT NOT NULL,
        updated_at      BIGINT NOT NULL
    );
    """
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(ddl)
    print(f"PostgreSQL initialized (db={os.getenv('PGDATABASE', 'krushiconnect')}, port={os.getenv('PGPORT', '5432')})")


def check_db_connection():
    """Verify PostgreSQL connectivity and return server version."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT version();")
            row = cur.fetchone()
            return row[0] if row else None


# ── Prediction History ────────────────────────────────────────────────────────

def log_prediction(prediction_type, request_payload, response_payload):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO prediction_history (prediction_type, request_payload, response_payload)
                VALUES (%s, %s, %s)
                RETURNING id;
                """,
                (prediction_type, Json(request_payload), Json(response_payload)),
            )
            return cur.fetchone()[0]


def get_predictions(limit=50):
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                SELECT id, prediction_type, request_payload, response_payload, created_at
                FROM prediction_history
                ORDER BY created_at DESC
                LIMIT %s;
                """,
                (limit,),
            )
            rows = cur.fetchall()
            for r in rows:
                r['created_at'] = r['created_at'].isoformat()
            return rows


# ── Marketplace ───────────────────────────────────────────────────────────────

def _serialize_listing(row):
    return {
        'id': row['id'],
        'type': row['type'],
        'name': row['name'],
        'phone': row['phone'],
        'crop': row['crop'],
        'quantity': row['quantity'],
        'unit': row['unit'],
        'price': row['price'],
        'state': row['state'],
        'harvestMonth': row['harvest_month'],
        'description': row['description'] or '',
        'organic': row['organic'],
        'certified': row['certified'],
        'urgent': row['urgent'],
        'ownerUid': row['owner_uid'],
        'ownerName': row['owner_name'],
        'ownerEmail': row['owner_email'],
        'ownerPhoto': row['owner_photo'],
        'createdAt': row['created_at'].isoformat() if row['created_at'] else None,
    }


def list_marketplace():
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM marketplace_listings ORDER BY created_at DESC;")
            return [_serialize_listing(r) for r in cur.fetchall()]


def create_marketplace_listing(data):
    listing_id = f"mkt_{uuid.uuid4().hex[:12]}"
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO marketplace_listings (
                    id, type, name, phone, crop, quantity, unit, price, state,
                    harvest_month, description, organic, certified, urgent,
                    owner_uid, owner_name, owner_email, owner_photo
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *;
                """,
                (
                    listing_id,
                    data.get('type', 'sell'),
                    data.get('name', ''),
                    data.get('phone', ''),
                    data.get('crop', ''),
                    float(data.get('quantity', 0)),
                    data.get('unit', 'Quintal'),
                    float(data.get('price', 0)),
                    data.get('state', ''),
                    data.get('harvestMonth'),
                    data.get('description', ''),
                    bool(data.get('organic', False)),
                    bool(data.get('certified', False)),
                    bool(data.get('urgent', False)),
                    data.get('ownerUid'),
                    data.get('ownerName'),
                    data.get('ownerEmail'),
                    data.get('ownerPhoto'),
                ),
            )
            return _serialize_listing(cur.fetchone())


def delete_marketplace_listing(listing_id, owner_uid=None):
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT owner_uid, owner_email FROM marketplace_listings WHERE id = %s;", (listing_id,))
            row = cur.fetchone()
            if not row:
                return 'not_found'
            if owner_uid is not None:
                allowed = {str(u) for u in owner_uid} if isinstance(owner_uid, (list, tuple, set)) else {str(owner_uid)}
                if row['owner_uid'] and row['owner_uid'] not in allowed and row.get('owner_email') not in allowed:
                    return 'forbidden'
                if not row['owner_uid'] and row.get('owner_email') not in allowed:
                    return 'forbidden'
            cur.execute("DELETE FROM marketplace_listings WHERE id = %s;", (listing_id,))
            return 'deleted'


# ── Cooperative Group Buying ──────────────────────────────────────────────────

def _serialize_group(row):
    return {
        'id': row['id'],
        'inputType': row['input_type'],
        'targetQty': row['target_qty'],
        'currentQty': row['current_qty'],
        'pricePerUnit': row['price_per_unit'],
        'state': row['state'],
        'deadline': row['deadline'],
        'description': row['description'] or '',
        'status': row['status'],
        'members': row['members'] or [],
        'creatorUid': row['creator_uid'],
        'creatorName': row['creator_name'],
        'creatorPhone': row['creator_phone'],
        'creatorPhoto': row['creator_photo'],
        'createdAt': row['created_at'].isoformat() if row['created_at'] else None,
    }


def list_coop_groups():
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM coop_groups ORDER BY created_at DESC;")
            return [_serialize_group(r) for r in cur.fetchall()]


def create_coop_group(data):
    group_id = f"coop_{uuid.uuid4().hex[:12]}"
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO coop_groups (
                    id, input_type, target_qty, current_qty, price_per_unit,
                    state, deadline, description, status, members,
                    creator_uid, creator_name, creator_phone, creator_photo
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING *;
                """,
                (
                    group_id,
                    data.get('inputType', ''),
                    int(data.get('targetQty', 0)),
                    int(data.get('currentQty', 0)),
                    float(data.get('pricePerUnit', 0)),
                    data.get('state', ''),
                    data.get('deadline', ''),
                    data.get('description', ''),
                    data.get('status', 'open'),
                    Json(data.get('members') or []),
                    data.get('creatorUid'),
                    data.get('creatorName'),
                    data.get('creatorPhone'),
                    data.get('creatorPhoto'),
                ),
            )
            return _serialize_group(cur.fetchone())


def join_coop_group(group_id, member_data):
    member = {k: v for k, v in member_data.items() if k != 'newTotal'}
    qty = int(member.get('qty', 0))
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM coop_groups WHERE id = %s FOR UPDATE;", (group_id,))
            row = cur.fetchone()
            if not row:
                return None
            members = list(row['members'] or [])
            members.append(member)
            new_qty = int(row['current_qty'] or 0) + qty
            new_status = 'ready' if new_qty >= int(row['target_qty']) else row['status']
            cur.execute(
                """
                UPDATE coop_groups
                SET members = %s, current_qty = %s, status = %s
                WHERE id = %s
                RETURNING *;
                """,
                (Json(members), new_qty, new_status, group_id),
            )
            return _serialize_group(cur.fetchone())


# ── Farm Profiles ─────────────────────────────────────────────────────────────

def _serialize_profile(row):
    return {
        'id': row['id'],
        'name': row['name'],
        'location': row['location'] or '',
        'state': row['state'],
        'area_hectare': row['area_hectare'],
        'soil_type': row['soil_type'],
        'primary_crop': row['primary_crop'],
        'seed_variety': row['seed_variety'],
        'fertilizer_used': row['fertilizer_used'],
        'rainfall_mm': row['rainfall_mm'],
        'temperature_c': row['temperature_c'],
        'season': row['season'],
        'notes': row['notes'] or '',
        'starred': row['starred'],
        'createdAt': row['created_at'],
        'updatedAt': row['updated_at'],
    }


def list_farm_profiles():
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM farm_profiles ORDER BY starred DESC, updated_at DESC;")
            return [_serialize_profile(r) for r in cur.fetchall()]


def upsert_farm_profile(data, profile_id=None):
    now_ms = int(time.time() * 1000)
    pid = profile_id or data.get('id') or f"fp_{now_ms}_{uuid.uuid4().hex[:6]}"
    created_at = int(data.get('createdAt') or now_ms)
    updated_at = now_ms
    with get_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                """
                INSERT INTO farm_profiles (
                    id, name, location, state, area_hectare, soil_type,
                    primary_crop, seed_variety, fertilizer_used, rainfall_mm,
                    temperature_c, season, notes, starred, created_at, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    name = EXCLUDED.name,
                    location = EXCLUDED.location,
                    state = EXCLUDED.state,
                    area_hectare = EXCLUDED.area_hectare,
                    soil_type = EXCLUDED.soil_type,
                    primary_crop = EXCLUDED.primary_crop,
                    seed_variety = EXCLUDED.seed_variety,
                    fertilizer_used = EXCLUDED.fertilizer_used,
                    rainfall_mm = EXCLUDED.rainfall_mm,
                    temperature_c = EXCLUDED.temperature_c,
                    season = EXCLUDED.season,
                    notes = EXCLUDED.notes,
                    starred = EXCLUDED.starred,
                    updated_at = EXCLUDED.updated_at
                RETURNING *;
                """,
                (
                    pid,
                    data.get('name', ''),
                    data.get('location', ''),
                    data.get('state', 'Gujarat'),
                    float(data.get('area_hectare', 1)),
                    data.get('soil_type', 'loamy'),
                    data.get('primary_crop', 'Wheat'),
                    data.get('seed_variety', 'Local'),
                    data.get('fertilizer_used', 'NPK'),
                    float(data.get('rainfall_mm', 500)),
                    float(data.get('temperature_c', 25)),
                    data.get('season', 'Kharif'),
                    data.get('notes', ''),
                    bool(data.get('starred', False)),
                    created_at,
                    updated_at,
                ),
            )
            return _serialize_profile(cur.fetchone())


def delete_farm_profile(profile_id):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM farm_profiles WHERE id = %s;", (profile_id,))
            return cur.rowcount > 0
