# backend/services/price_predictor.py
import os
from datetime import date as dt_date, timedelta

import joblib
import numpy as np
import pandas as pd
import tensorflow as tf
from sklearn.preprocessing import MinMaxScaler
from tensorflow.keras.models import load_model


class PricePredictor:
    def __init__(self, model_dir='models', data_path='data/historical_prices_large.csv'):
        self.model_dir = model_dir
        self.data_path = data_path
        self.df = pd.read_csv(data_path, parse_dates=['date'])

        # Pre-index historical series and last dates by (crop, market) for fast lookup
        self._series_cache = {}
        self._last_date_cache = {}
        self._prophet_cache = {}
        self._lstm_cache = {}

        for (crop, market), grp in self.df.groupby(['crop_name', 'market']):
            grp_sorted = grp.sort_values('date')
            self._series_cache[(crop, market)] = grp_sorted['price_per_qtl'].values.reshape(-1, 1)
            self._last_date_cache[(crop, market)] = grp_sorted['date'].max()

        print("✅ PricePredictor initialized")

    def predict(self, payload):
        crop = payload.get('crop_name', '').strip()
        market = payload.get('market', '').strip()

        if not crop or not market:
            return {"error": "Both 'crop_name' and 'market' are required fields."}

        model_type = payload.get('model_type', 'prophet').strip().lower()

        try:
            periods = max(1, min(int(payload.get('periods', 30)), 365))
        except (ValueError, TypeError):
            return {"error": "'periods' must be an integer between 1 and 365."}

        if model_type == 'prophet':
            return self._predict_prophet(crop, market, periods)
        elif model_type == 'lstm':
            return self._predict_lstm(crop, market, periods)
        else:
            return {"error": "model_type must be 'prophet' or 'lstm'"}

    # ── Prophet ───────────────────────────────────────────────────────────────
    def _predict_prophet(self, crop, market, periods):
        model_file = os.path.join(self.model_dir, f'prophet_{crop}_{market}.pkl')

        if not os.path.exists(model_file):
            return self._linear_fallback(crop, market, periods)

        try:
            key = (crop, market)
            m = self._prophet_cache.get(key)
            if m is None:
                m = joblib.load(model_file)
                self._prophet_cache[key] = m

            future = m.make_future_dataframe(periods=periods)
            forecast = m.predict(future)
            out = (
                forecast[['ds', 'yhat', 'yhat_lower', 'yhat_upper']]
                .tail(periods)
                .rename(columns={
                    'ds': 'date',
                    'yhat': 'predicted_price',
                    'yhat_lower': 'lower_bound',
                    'yhat_upper': 'upper_bound',
                })
            ).copy()

            today = pd.Timestamp(dt_date.today())
            forecast_start = pd.to_datetime(out['date'].iloc[0])
            if forecast_start < today:
                day_shift = (today - forecast_start).days + 1
                out['date'] = pd.to_datetime(out['date']) + pd.Timedelta(days=day_shift)

            out['date'] = pd.to_datetime(out['date']).dt.strftime('%Y-%m-%d')
            return {
                "model": "prophet",
                "crop": crop,
                "market": market,
                "forecast": out.to_dict(orient='records'),
            }
        except Exception as e:
            print(f"❌ Prophet prediction error for {crop}-{market}: {e}")
            return self._linear_fallback(crop, market, periods)

    # ── LSTM ──────────────────────────────────────────────────────────────────
    def _predict_lstm(self, crop, market, periods):
        lstm_file = os.path.join(self.model_dir, f'lstm_price_{crop}_{market}.keras')
        scaler_file = os.path.join(self.model_dir, f'lstm_scaler_{crop}_{market}.pkl')

        if not os.path.exists(lstm_file):
            print(f"⚠️ No LSTM model for {crop}-{market}, falling back to Prophet")
            result = self._predict_prophet(crop, market, periods)
            result['model'] = 'lstm_fallback_prophet'
            result['warning'] = f"LSTM not yet trained for {crop}/{market}. Showing Prophet forecast."
            return result

        series = self._get_series(crop, market)
        if series is None:
            return {"error": f"No historical data for crop='{crop}', market='{market}'."}

        try:
            key = (crop, market)
            cached = self._lstm_cache.get(key)
            if cached is not None:
                rollout_fn, scaler = cached
            else:
                lstm_model = load_model(lstm_file, compile=False)
                if os.path.exists(scaler_file):
                    scaler = joblib.load(scaler_file)
                else:
                    scaler = MinMaxScaler()
                    scaler.fit(series)

                @tf.function(input_signature=[
                    tf.TensorSpec(shape=[1, 30, 1], dtype=tf.float32),
                    tf.TensorSpec(shape=[], dtype=tf.int32),
                ])
                def rollout_fn(window, steps):
                    ta = tf.TensorArray(dtype=tf.float32, size=steps)
                    cur = window
                    for i in tf.range(steps):
                        p = lstm_model(cur, training=False)
                        ta = ta.write(i, p[0, 0])
                        cur = tf.concat([cur[:, 1:, :], tf.reshape(p, (1, 1, 1))], axis=1)
                    return ta.stack()

                self._lstm_cache[key] = (rollout_fn, scaler)

            seq_len = 30
            scaled = scaler.transform(series)
            if len(scaled) < seq_len:
                return {"error": f"Not enough historical data to run LSTM (need ≥{seq_len} records)."}

            window = tf.constant(scaled[-seq_len:].astype(np.float32).reshape(1, seq_len, 1))
            preds_scaled = rollout_fn(window, tf.constant(periods, dtype=tf.int32)).numpy().reshape(-1, 1)

            inv_preds = scaler.inverse_transform(preds_scaled).flatten()

            last_date = self._last_date_cache.get(key)
            today = pd.Timestamp(dt_date.today())
            base_date = today if (today - last_date).days > 60 else last_date

            forecast = [
                {
                    "date": (base_date + timedelta(days=i + 1)).strftime('%Y-%m-%d'),
                    "predicted_price": round(float(price), 2),
                }
                for i, price in enumerate(inv_preds)
            ]
            return {"model": "lstm", "crop": crop, "market": market, "forecast": forecast}

        except Exception as e:
            print(f"❌ LSTM prediction error for {crop}-{market}: {e}")
            return {"error": f"LSTM inference failed: {str(e)}"}

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _get_series(self, crop, market):
        """Return cached price series as (N,1) numpy array or None if empty."""
        return self._series_cache.get((crop, market))

    def _linear_fallback(self, crop, market, periods):
        """Linear trend extrapolation when no model file exists."""
        series = self._get_series(crop, market)
        if series is None or len(series) == 0:
            return {"error": f"No model or historical data found for crop='{crop}', market='{market}'."}

        try:
            df_s = self.df[
                (self.df['crop_name'] == crop) & (self.df['market'] == market)
            ].sort_values('date').tail(120).copy()

            df_s['ds_ord'] = df_s['date'].map(pd.Timestamp.toordinal)
            coeffs = np.polyfit(df_s['ds_ord'], df_s['price_per_qtl'], 1)
            slope, intercept = float(coeffs[0]), float(coeffs[1])
            last_date = df_s['date'].max()

            today = pd.Timestamp(dt_date.today())
            base_date = today if (today - last_date).days > 60 else last_date

            forecast = [
                {
                    "date": (base_date + timedelta(days=i)).strftime('%Y-%m-%d'),
                    "predicted_price": round(intercept + slope * (base_date + timedelta(days=i)).toordinal(), 2),
                }
                for i in range(1, periods + 1)
            ]
            return {"model": "linear_fallback", "crop": crop, "market": market, "forecast": forecast}
        except Exception as e:
            return {"error": f"Linear fallback failed: {str(e)}"}
