"""
LEGACY STREAMLIT TRAINING PROTOTYPE (Preserved for reference only).

Authoritative ML forecasting training runs via Django management command:
    python manage.py train_aqi_models
"""

import pathlib
import pickle
import streamlit as st
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score

ARCHIVE_DIR = pathlib.Path(__file__).resolve().parent / "legacy_archive"

st.title("Legacy Streamlit Trainer (Deprecated)")
st.warning(
    "Deprecated prototype: For genuine chronological AQI forecasting, use "
    "`python manage.py ingest_historical_data` and `python manage.py train_aqi_models`."
)

def get_risk(aqi):
    if aqi <= 50:
        return "Healthy"
    elif aqi <= 100:
        return "Moderate"
    elif aqi <= 200:
        return "Unhealthy"
    return "Hazardous"

file = st.file_uploader("Upload CSV Dataset", type=["csv"])
if file:
    df = pd.read_csv(file)
    df.columns = df.columns.str.strip()
    needed = ["City", "Factory_Type", "AQI", "PM2.5", "PM10", "NO2", "SO2", "CO"]
    if all(col in df.columns for col in needed):
        df = df[needed].dropna()
        df["Risk"] = df["AQI"].apply(get_risk)
        if st.button("Train Legacy Prototype (Writes to legacy_archive/)"):
            ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
            cities = {c: i for i, c in enumerate(df["City"].unique())}
            factories = {f: i for i, f in enumerate(df["Factory_Type"].unique())}
            df["City_Code"] = df["City"].map(cities)
            df["Factory_Code"] = df["Factory_Type"].map(factories)
            X = df[["Factory_Code", "PM2.5", "PM10", "NO2", "SO2", "CO"]]
            y = df["Risk"]
            X_train, X_test, y_train, y_test = train_test_split(
                X, y, test_size=0.2, random_state=42, stratify=y
            )
            model = RandomForestClassifier(n_estimators=150, max_depth=10, min_samples_split=5, random_state=42)
            model.fit(X_train, y_train)
            with open(ARCHIVE_DIR / "model.pkl", "wb") as f:
                pickle.dump(model, f)
            acc = accuracy_score(y_test, model.predict(X_test))
            st.success(f"Legacy model saved to legacy_archive/ — Accuracy: {round(acc * 100, 2)}%")
    else:
        st.error("Required CSV columns missing.")
