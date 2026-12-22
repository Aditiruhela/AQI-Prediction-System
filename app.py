"""
LEGACY STREAMLIT PROTOTYPE (Preserved for reference / offline exploration only).

BreatheIQ's production web application is the Django platform (`python manage.py runserver`).
This legacy script reads strictly from `legacy_archive/` and does not affect Django.
"""

import pickle
import pathlib
import streamlit as st
import matplotlib.pyplot as plt

ARCHIVE_DIR = pathlib.Path(__file__).resolve().parent / "legacy_archive"

st.set_page_config(page_title="BreatheIQ Legacy Streamlit Prototype", layout="centered")
st.title("BreatheIQ – Legacy Streamlit Tool")
st.warning(
    "Deprecated prototype: BreatheIQ's primary web application, scientific CPCB AQI engine, "
    "real-time Open-Meteo/CPCB integration, and ML forecasting run in Django (`python manage.py runserver`)."
)

def risk(aqi):
    if aqi <= 50:
        return "Good"
    elif aqi <= 100:
        return "Satisfactory"
    elif aqi <= 200:
        return "Moderately Polluted"
    elif aqi <= 300:
        return "Poor"
    elif aqi <= 400:
        return "Very Poor"
    return "Severe"

def calc_aqi(p1, p2, n, s, c):
    # Legacy approximation kept only for historical comparison inside legacy_archive
    return 0.35 * p1 + 0.25 * p2 + 0.15 * n + 0.10 * s + 8 * c

try:
    with open(ARCHIVE_DIR / "city_mapping.pkl", "rb") as f:
        cities = pickle.load(f)
    with open(ARCHIVE_DIR / "training_dataset.pkl", "rb") as f:
        df = pickle.load(f)
except Exception as exc:
    st.error(f"Legacy archive artifacts not found in {ARCHIVE_DIR}: {exc}")
    st.stop()

city = st.selectbox("Select City (Legacy Dataset)", list(cities.keys()))
city_df = df[df["City"] == city]
st.write("Recorded Factory Categories:", ", ".join(city_df["Factory_Type"].unique()))

row = city_df.sort_values("AQI", ascending=False).iloc[0]
pm25 = st.number_input("PM2.5 (µg/m³)", value=float(row["PM2.5"]), min_value=0.0)
pm10 = st.number_input("PM10 (µg/m³)", value=float(row["PM10"]), min_value=0.0)
no2 = st.number_input("NO2 (µg/m³)", value=float(row["NO2"]), min_value=0.0)
so2 = st.number_input("SO2 (µg/m³)", value=float(row["SO2"]), min_value=0.0)
co = st.number_input("CO (mg/m³)", value=float(row["CO"]), min_value=0.0)

if st.button("Analyze (Legacy Approx.)"):
    aqi = calc_aqi(pm25, pm10, no2, so2, co)
    st.write("Legacy AQI Estimate:", round(aqi, 2), "| Category:", risk(aqi))
    fig, ax = plt.subplots()
    ax.bar(["PM2.5", "PM10", "NO2", "SO2", "CO"], [pm25, pm10, no2, so2, co])
    st.pyplot(fig)
