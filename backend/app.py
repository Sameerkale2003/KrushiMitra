# app.py
import os
from dotenv import load_dotenv
from flask import Flask, g, jsonify, request
from flask_cors import CORS

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env'))

from auth_models import build_sqlalchemy_uri, sql_db
from auth_routes import auth_bp, token_required
from services.price_predictor import PricePredictor
from services.yield_estimator import YieldEstimator
from services.crop_recommendation import CropRecommender
import db

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = build_sqlalchemy_uri()
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.getenv('JWT_SECRET_KEY', '')

CORS(
    app,
    resources={r"/api/*": {"origins": "*"}},
    allow_headers=["Content-Type", "Authorization"],
)

sql_db.init_app(app)
app.register_blueprint(auth_bp)

# Initialize PostgreSQL schema at startup (SQLAlchemy auth tables + existing app tables)
try:
    with app.app_context():
        sql_db.create_all()
    db.init_db()
except Exception as e:
    print(f"⚠️ PostgreSQL initialization failed: {e}")

# Initialize ML services once at startup
price_predictor  = PricePredictor()
yield_estimator  = YieldEstimator()
crop_recommender = CropRecommender()


def _safe_log_prediction(pred_type, req_payload, res_payload):
    try:
        db.log_prediction(pred_type, req_payload, res_payload)
    except Exception as e:
        print(f"⚠️ Could not log {pred_type} prediction to PostgreSQL: {e}")


# ── Price Prediction ──────────────────────────────────────────────────────────
@app.route('/api/predict_price', methods=['POST'])
def predict_price():
    try:
        payload = request.json or {}
        print(f"[predict_price] request: {payload}")
        res = price_predictor.predict(payload)
        print(f"[predict_price] response: {res}")

        if 'error' in res and 'forecast' not in res:
            return jsonify(res), 400
        _safe_log_prediction('price', payload, res)
        return jsonify(res), 200

    except Exception as e:
        print(f"[predict_price] unhandled error: {e}")
        return jsonify({'error': str(e), 'forecast': []}), 500


# ── Yield Estimation ──────────────────────────────────────────────────────────
@app.route('/api/estimate_yield', methods=['POST'])
def estimate_yield():
    try:
        payload = request.json or {}
        print(f"[estimate_yield] request: {payload}")
        res = yield_estimator.predict(payload)
        print(f"[estimate_yield] response: {res}")
        _safe_log_prediction('yield', payload, res)
        return jsonify(res), 200

    except Exception as e:
        print(f"[estimate_yield] unhandled error: {e}")
        return jsonify({
            'error':        str(e),
            'class_index':  1,
            'yield_class':  'Medium (900–2200 kg/ha)',
            'confidence':   0.5,
        }), 500


# ── Crop Recommendation ───────────────────────────────────────────────────────
@app.route('/api/recommend_crop', methods=['POST'])
def recommend_crop():
    try:
        payload = request.json or {}
        print(f"[recommend_crop] request: {payload}")
        res = crop_recommender.predict(payload)
        print(f"[recommend_crop] response: {res}")

        if 'recommended_crop' not in res:
            res['recommended_crop'] = res.get('prediction') or res.get('crop') or 'Wheat'

        _safe_log_prediction('crop', payload, res)
        return jsonify(res), 200

    except Exception as e:
        print(f"[recommend_crop] unhandled error: {e}")
        return jsonify({
            'error':            str(e),
            'recommended_crop': 'Wheat',
            'confidence':       0.5,
        }), 500


# ── Prediction History (Protected) ────────────────────────────────────────────
@app.route('/api/predictions', methods=['GET'])
@token_required
def list_predictions():
    try:
        limit = max(1, min(int(request.args.get('limit', 50)), 200))
        return jsonify(db.get_predictions(limit=limit)), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ── Marketplace (PostgreSQL) ──────────────────────────────────────────────────
@app.route('/api/marketplace', methods=['GET'])
def get_marketplace():
    try:
        return jsonify(db.list_marketplace()), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/marketplace', methods=['POST'])
@token_required
def post_marketplace():
    try:
        payload = dict(request.json or {})
        user = g.current_user
        payload['ownerUid'] = str(user.id)
        payload['ownerName'] = payload.get('ownerName') or user.name
        payload['ownerEmail'] = user.email
        payload['ownerPhoto'] = None
        created = db.create_marketplace_listing(payload)
        return jsonify(created), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/marketplace/<listing_id>', methods=['DELETE'])
@token_required
def remove_marketplace(listing_id):
    try:
        user = g.current_user
        status = db.delete_marketplace_listing(
            listing_id,
            owner_uid={str(user.id), user.email},
        )
        if status == 'not_found':
            return jsonify({'error': 'Listing not found'}), 404
        if status == 'forbidden':
            return jsonify({'error': 'Not your listing'}), 403
        return jsonify({'deleted': True, 'id': listing_id}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ── Cooperative Group Buying (PostgreSQL) ─────────────────────────────────────
@app.route('/api/coop_groups', methods=['GET'])
def get_coop_groups():
    try:
        return jsonify(db.list_coop_groups()), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/coop_groups', methods=['POST'])
@token_required
def post_coop_group():
    try:
        payload = dict(request.json or {})
        user = g.current_user
        payload['creatorUid'] = str(user.id)
        payload['creatorName'] = payload.get('creatorName') or user.name
        payload['creatorPhoto'] = None
        created = db.create_coop_group(payload)
        return jsonify(created), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/coop_groups/<group_id>/join', methods=['POST'])
@token_required
def post_join_coop_group(group_id):
    try:
        payload = dict(request.json or {})
        user = g.current_user
        payload['uid'] = str(user.id)
        payload['name'] = payload.get('name') or user.name
        payload['photo'] = None
        updated = db.join_coop_group(group_id, payload)
        if updated is None:
            return jsonify({'error': 'Group not found'}), 404
        return jsonify(updated), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ── Farm Profiles (PostgreSQL, Protected) ─────────────────────────────────────
@app.route('/api/farm_profiles', methods=['GET'])
@token_required
def get_farm_profiles():
    try:
        return jsonify(db.list_farm_profiles()), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/farm_profiles', methods=['POST'])
@token_required
def create_farm_profile():
    try:
        payload = request.json or {}
        saved = db.upsert_farm_profile(payload)
        return jsonify(saved), 201
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/farm_profiles/<profile_id>', methods=['PUT'])
@token_required
def update_farm_profile(profile_id):
    try:
        payload = request.json or {}
        saved = db.upsert_farm_profile(payload, profile_id=profile_id)
        return jsonify(saved), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/api/farm_profiles/<profile_id>', methods=['DELETE'])
@token_required
def remove_farm_profile(profile_id):
    try:
        deleted = db.delete_farm_profile(profile_id)
        if not deleted:
            return jsonify({'error': 'Profile not found'}), 404
        return jsonify({'deleted': True, 'id': profile_id}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ── Health check ──────────────────────────────────────────────────────────────
@app.route('/api/ping')
def ping():
    try:
        version = db.check_db_connection()
        return jsonify({
            "status": "ok",
            "database": "postgresql",
            "db_name": os.getenv('PGDATABASE', 'krushiconnect'),
            "db_connected": True,
            "db_version": version,
        }), 200
    except Exception as e:
        return jsonify({
            "status": "degraded",
            "database": "postgresql",
            "db_connected": False,
            "error": str(e),
        }), 500


if __name__ == '__main__':
    print("=" * 50)
    print("Starting Flask Server on port 5000")
    print("=" * 50)
    app.run(debug=True, use_reloader=False, host='0.0.0.0', port=5000)
