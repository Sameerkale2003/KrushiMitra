"""
Non-destructive migration script: Firebase Firestore / Auth / localStorage -> PostgreSQL.

This script NEVER deletes or modifies existing Firebase records.
It reads records from Firebase (via Firestore REST API or Firebase Admin SDK)
and/or exported localStorage JSON files, and idempotently inserts them into PostgreSQL.

Usage examples:
  python migrate_firebase_to_postgres.py --project-id krushiconnect-ec76d
  python migrate_firebase_to_postgres.py --service-account serviceAccountKey.json
  python migrate_firebase_to_postgres.py --localstorage-json local_export.json
  python migrate_firebase_to_postgres.py --users-json firebase_users.json --default-password ChangeMe@123
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
from flask import Flask
from psycopg2.extras import Json

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)
load_dotenv(os.path.join(BASE_DIR, '.env'))

import db as pg_db
from auth_models import User, build_sqlalchemy_uri, sql_db


def _decode_firestore_value(val: dict):
    """Convert a Firestore REST API typed value into a native Python value."""
    if 'stringValue' in val:
        return val['stringValue']
    if 'integerValue' in val:
        return int(val['integerValue'])
    if 'doubleValue' in val:
        return float(val['doubleValue'])
    if 'booleanValue' in val:
        return bool(val['booleanValue'])
    if 'timestampValue' in val:
        return val['timestampValue']
    if 'nullValue' in val:
        return None
    if 'arrayValue' in val:
        return [_decode_firestore_value(v) for v in val['arrayValue'].get('values', [])]
    if 'mapValue' in val:
        fields = val['mapValue'].get('fields', {})
        return {k: _decode_firestore_value(v) for k, v in fields.items()}
    return None


def fetch_firestore_collection_rest(project_id: str, collection: str) -> list[dict]:
    """Read documents from Firestore REST API (non-destructive)."""
    url = (
        f"https://firestore.googleapis.com/v1/projects/{project_id}"
        f"/databases/(default)/documents/{collection}"
    )
    docs = []
    page_token = None
    while True:
        params = {'pageSize': 200}
        if page_token:
            params['pageToken'] = page_token
        resp = requests.get(url, params=params, timeout=15)
        if resp.status_code == 404:
            return []
        if resp.status_code in (401, 403):
            print(f"⚠️ Firestore REST access denied for '{collection}' (status {resp.status_code}). Use --service-account if rules require auth.")
            return []
        resp.raise_for_status()
        payload = resp.json()
        for doc in payload.get('documents', []):
            doc_id = doc['name'].rsplit('/', 1)[-1]
            fields = {k: _decode_firestore_value(v) for k, v in doc.get('fields', {}).items()}
            fields['id'] = fields.get('id') or doc_id
            docs.append(fields)
        page_token = payload.get('nextPageToken')
        if not page_token:
            break
    return docs


def fetch_firestore_collection_admin(firestore_client, collection: str) -> list[dict]:
    """Read documents using firebase-admin Firestore client (non-destructive)."""
    docs = []
    for snap in firestore_client.collection(collection).stream():
        data = snap.to_dict() or {}
        data['id'] = data.get('id') or snap.id
        docs.append(data)
    return docs


def upsert_marketplace_records(records: list[dict]) -> int:
    inserted = 0
    with pg_db.get_conn() as conn:
        with conn.cursor() as cur:
            for item in records:
                item_id = str(item.get('id') or '')
                if not item_id:
                    continue
                created_at = item.get('createdAt') or datetime.now(timezone.utc).isoformat()
                cur.execute(
                    """
                    INSERT INTO marketplace_listings (
                        id, type, name, phone, crop, quantity, unit, price, state,
                        harvest_month, description, organic, certified, urgent,
                        owner_uid, owner_name, owner_email, owner_photo, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING;
                    """,
                    (
                        item_id,
                        item.get('type', 'sell'),
                        item.get('name', item.get('ownerName', 'Farmer')),
                        str(item.get('phone', '')),
                        item.get('crop', ''),
                        float(item.get('quantity') or 0),
                        item.get('unit', 'Quintal'),
                        float(item.get('price') or 0),
                        item.get('state', ''),
                        item.get('harvestMonth') or item.get('harvest_month'),
                        item.get('description', ''),
                        bool(item.get('organic', False)),
                        bool(item.get('certified', False)),
                        bool(item.get('urgent', False)),
                        item.get('ownerUid') or item.get('owner_uid'),
                        item.get('ownerName') or item.get('owner_name'),
                        item.get('ownerEmail') or item.get('owner_email'),
                        item.get('ownerPhoto') or item.get('owner_photo'),
                        created_at,
                    ),
                )
                inserted += cur.rowcount
    return inserted


def upsert_coop_records(records: list[dict]) -> int:
    inserted = 0
    with pg_db.get_conn() as conn:
        with conn.cursor() as cur:
            for g in records:
                group_id = str(g.get('id') or '')
                if not group_id:
                    continue
                created_at = g.get('createdAt') or datetime.now(timezone.utc).isoformat()
                cur.execute(
                    """
                    INSERT INTO coop_groups (
                        id, input_type, target_qty, current_qty, price_per_unit,
                        state, deadline, description, status, members,
                        creator_uid, creator_name, creator_phone, creator_photo, created_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (id) DO NOTHING;
                    """,
                    (
                        group_id,
                        g.get('inputType') or g.get('input_type', ''),
                        int(g.get('targetQty') or g.get('target_qty') or 0),
                        int(g.get('currentQty') or g.get('current_qty') or 0),
                        float(g.get('pricePerUnit') or g.get('price_per_unit') or 0),
                        g.get('state', ''),
                        str(g.get('deadline', '')),
                        g.get('description', ''),
                        g.get('status', 'open'),
                        Json(g.get('members') or []),
                        g.get('creatorUid') or g.get('creator_uid'),
                        g.get('creatorName') or g.get('creator_name'),
                        g.get('creatorPhone') or g.get('creator_phone'),
                        g.get('creatorPhoto') or g.get('creator_photo'),
                        created_at,
                    ),
                )
                inserted += cur.rowcount
    return inserted


def migrate_users(users_data: list[dict], default_password: str) -> int:
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = build_sqlalchemy_uri()
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    sql_db.init_app(app)

    inserted = 0
    with app.app_context():
        sql_db.create_all()
        for entry in users_data:
            email = (entry.get('email') or '').strip().lower()
            if not email:
                continue
            if User.query.filter_by(email=email).first() is not None:
                continue
            name = (entry.get('displayName') or entry.get('name') or email.split('@')[0]).strip()
            raw_pwd = entry.get('password') or default_password
            user = User(name=name, email=email)
            user.set_password(raw_pwd)
            sql_db.session.add(user)
            inserted += 1
        sql_db.session.commit()
    return inserted


def main():
    parser = argparse.ArgumentParser(description='Migrate Firebase / localStorage data to PostgreSQL (non-destructive).')
    parser.add_argument('--project-id', default=os.getenv('FIREBASE_PROJECT_ID', 'krushiconnect-ec76d'))
    parser.add_argument('--service-account', help='Path to Firebase service account JSON (uses firebase-admin if installed)')
    parser.add_argument('--localstorage-json', help='Path to exported localStorage JSON (keys: krushi_mkt_v2, krushi_coop_v1)')
    parser.add_argument('--users-json', help='Path to Firebase Auth exported users JSON')
    parser.add_argument('--default-password', default='KrushiMitra@123', help='Temporary password assigned to migrated users without a password')
    args = parser.parse_args()

    pg_db.init_db()

    marketplace_records = []
    coop_records = []

    if args.service_account:
        try:
            import firebase_admin
            from firebase_admin import credentials, firestore
        except ImportError:
            print("❌ firebase-admin is not installed. Run: pip install firebase-admin")
            sys.exit(1)
        cred = credentials.Certificate(args.service_account)
        firebase_admin.initialize_app(cred)
        fs = firestore.client()
        for col in ('marketplace', 'marketplace_listings'):
            marketplace_records.extend(fetch_firestore_collection_admin(fs, col))
        for col in ('coop_groups', 'coopGroups'):
            coop_records.extend(fetch_firestore_collection_admin(fs, col))
    else:
        for col in ('marketplace', 'marketplace_listings'):
            marketplace_records.extend(fetch_firestore_collection_rest(args.project_id, col))
        for col in ('coop_groups', 'coopGroups'):
            coop_records.extend(fetch_firestore_collection_rest(args.project_id, col))

    if args.localstorage_json:
        with open(args.localstorage_json, 'r', encoding='utf-8') as f:
            ls_data = json.load(f)
        if isinstance(ls_data, dict):
            mkt = ls_data.get('krushi_mkt_v2') or ls_data.get('marketplace') or []
            coop = ls_data.get('krushi_coop_v1') or ls_data.get('coop_groups') or []
            if isinstance(mkt, str):
                mkt = json.loads(mkt)
            if isinstance(coop, str):
                coop = json.loads(coop)
            marketplace_records.extend(mkt)
            coop_records.extend(coop)

    mkt_count = upsert_marketplace_records(marketplace_records)
    coop_count = upsert_coop_records(coop_records)
    print(f"✅ Marketplace migrated: {mkt_count} new rows (from {len(marketplace_records)} source docs)")
    print(f"✅ Coop groups migrated: {coop_count} new rows (from {len(coop_records)} source docs)")

    if args.users_json:
        with open(args.users_json, 'r', encoding='utf-8') as f:
            raw_users = json.load(f)
        users_list = raw_users.get('users', []) if isinstance(raw_users, dict) else raw_users
        u_count = migrate_users(users_list, args.default_password)
        print(f"✅ Users migrated: {u_count} new accounts")


if __name__ == '__main__':
    main()
