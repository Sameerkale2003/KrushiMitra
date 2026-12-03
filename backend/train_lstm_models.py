"""
Train and save LSTM price forecasting models and scalers for every (crop, market) pair
in backend/data/historical_prices_large.csv so LSTM Neural Network mode runs directly
without falling back to Prophet.
"""

import os
import tempfile
os.environ.setdefault("TF_ENABLE_ONEDNN_OPTS", "0")
os.environ.setdefault("KERAS_HOME", os.path.join(tempfile.gettempdir(), "keras_home"))

import joblib
import numpy as np
import pandas as pd
import tensorflow as tf
from sklearn.preprocessing import MinMaxScaler
from tensorflow.keras.callbacks import EarlyStopping
from tensorflow.keras.layers import Dense, Dropout, LSTM
from tensorflow.keras.models import Sequential

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_PATH = os.path.join(BASE_DIR, "data", "historical_prices_large.csv")
MODELS_DIR = os.path.join(BASE_DIR, "models")
os.makedirs(MODELS_DIR, exist_ok=True)

SEQ_LEN = 30
MAX_POINTS = 730  # Recent 2 years keeps sequence training fast and relevant


def train_all():
    tf.random.set_seed(42)
    np.random.seed(42)

    df = pd.read_csv(DATA_PATH, parse_dates=["date"])
    groups = list(df.groupby(["crop_name", "market"]))
    print(f"Found {len(groups)} (crop, market) pairs in {DATA_PATH}")

    for idx, ((crop, market), grp) in enumerate(groups, 1):
        model_file = os.path.join(MODELS_DIR, f"lstm_price_{crop}_{market}.keras")
        scaler_file = os.path.join(MODELS_DIR, f"lstm_scaler_{crop}_{market}.pkl")

        grp = grp.sort_values("date").tail(MAX_POINTS)
        series = grp["price_per_qtl"].values.reshape(-1, 1)
        if len(series) <= SEQ_LEN + 10:
            print(f"  [{idx}/{len(groups)}] Skipping {crop}-{market}: insufficient rows ({len(series)})")
            continue

        scaler = MinMaxScaler()
        scaled = scaler.fit_transform(series)
        joblib.dump(scaler, scaler_file)

        X_seq, y_seq = [], []
        for i in range(len(scaled) - SEQ_LEN):
            X_seq.append(scaled[i : i + SEQ_LEN])
            y_seq.append(scaled[i + SEQ_LEN])
        X_seq = np.array(X_seq, dtype=np.float32)
        y_seq = np.array(y_seq, dtype=np.float32)

        model = Sequential([
            LSTM(32, return_sequences=True, input_shape=(SEQ_LEN, 1)),
            Dropout(0.15),
            LSTM(16),
            Dense(1),
        ])
        model.compile(optimizer="adam", loss="mse")
        es = EarlyStopping(monitor="val_loss", patience=3, restore_best_weights=True)
        model.fit(
            X_seq,
            y_seq,
            validation_split=0.1,
            epochs=15,
            batch_size=32,
            verbose=0,
            callbacks=[es],
        )
        model.save(model_file)
        print(f"  [{idx}/{len(groups)}] Saved LSTM model + scaler for {crop}-{market}")

    print("All LSTM models trained and saved successfully!")


if __name__ == "__main__":
    train_all()
