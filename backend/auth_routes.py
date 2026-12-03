import os
import re
import uuid
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Blueprint, current_app, g, jsonify, request

from auth_models import RevokedToken, User, sql_db

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

EMAIL_REGEX = re.compile(r'^[^\s@]+@[^\s@]+\.[^\s@]+$')
JWT_ALGORITHM = 'HS256'


def _get_jwt_secret() -> str:
    secret = os.getenv('JWT_SECRET_KEY') or current_app.config.get('SECRET_KEY')
    if not secret:
        raise RuntimeError('JWT_SECRET_KEY is not configured in environment.')
    return secret


def _get_jwt_expiry_hours() -> int:
    try:
        return max(1, int(os.getenv('JWT_EXPIRES_HOURS', '24')))
    except (TypeError, ValueError):
        return 24


def create_access_token(user: User) -> str:
    """Create a signed JWT containing user identity and a unique jti for revocation."""
    now = datetime.now(timezone.utc)
    exp = now + timedelta(hours=_get_jwt_expiry_hours())
    payload = {
        'sub': str(user.id),
        'email': user.email,
        'name': user.name,
        'jti': str(uuid.uuid4()),
        'iat': now,
        'exp': exp,
    }
    return jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)


def _extract_bearer_token() -> str | None:
    auth_header = request.headers.get('Authorization', '').strip()
    if auth_header.lower().startswith('bearer '):
        token = auth_header[7:].strip()
        return token or None
    return None


def authenticate_request():
    """Validate Authorization Bearer JWT against signature, expiry, revocation list, and DB user."""
    token = _extract_bearer_token()
    if not token:
        return None, None, ('Authentication required. Missing Bearer token.', 401)

    try:
        payload = jwt.decode(token, _get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None, None, ('Session expired. Please log in again.', 401)
    except jwt.InvalidTokenError:
        return None, None, ('Invalid authentication token.', 401)

    jti = payload.get('jti')
    if not jti:
        return None, None, ('Invalid token payload.', 401)

    revoked = RevokedToken.query.filter_by(jti=jti).first()
    if revoked is not None:
        return None, None, ('Session has been logged out. Please log in again.', 401)

    try:
        user_id = int(payload.get('sub'))
    except (TypeError, ValueError):
        return None, None, ('Invalid token subject.', 401)

    user = sql_db.session.get(User, user_id)
    if user is None:
        return None, None, ('User account no longer exists.', 401)

    return user, payload, None


def token_required(fn):
    """Protect a Flask route so only requests with a valid, non-revoked JWT can proceed."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user, payload, err = authenticate_request()
        if err:
            msg, status = err
            return jsonify({'error': msg}), status
        g.current_user = user
        g.token_payload = payload
        return fn(*args, **kwargs)
    return wrapper


@auth_bp.route('/register', methods=['POST'])
def register():
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''

    if len(name) < 2:
        return jsonify({'error': 'Name must be at least 2 characters long.'}), 400
    if not EMAIL_REGEX.match(email):
        return jsonify({'error': 'Please enter a valid email address.'}), 400
    if len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters long.'}), 400

    existing = User.query.filter_by(email=email).first()
    if existing is not None:
        return jsonify({'error': 'An account with this email already exists.'}), 409

    user = User(name=name, email=email)
    user.set_password(password)
    sql_db.session.add(user)
    sql_db.session.commit()

    token = create_access_token(user)
    return jsonify({
        'message': 'Registration successful.',
        'token': token,
        'user': user.to_dict(),
    }), 201


@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''

    if not email or not password:
        return jsonify({'error': 'Email and password are required.'}), 400

    user = User.query.filter_by(email=email).first()
    if user is None or not user.check_password(password):
        return jsonify({'error': 'Invalid email or password.'}), 401

    token = create_access_token(user)
    return jsonify({
        'message': 'Login successful.',
        'token': token,
        'user': user.to_dict(),
    }), 200


@auth_bp.route('/logout', methods=['POST'])
@token_required
def logout():
    payload = g.token_payload
    jti = payload['jti']
    exp_ts = payload.get('exp')
    expires_at = datetime.fromtimestamp(exp_ts, tz=timezone.utc) if exp_ts else None

    if RevokedToken.query.filter_by(jti=jti).first() is None:
        sql_db.session.add(RevokedToken(jti=jti, expires_at=expires_at))
        sql_db.session.commit()

    return jsonify({'message': 'Logged out successfully.'}), 200


@auth_bp.route('/me', methods=['GET'])
@token_required
def me():
    return jsonify({'user': g.current_user.to_dict()}), 200
