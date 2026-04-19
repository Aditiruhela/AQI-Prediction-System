import streamlit as st
import pandas as pd
import pickle
import matplotlib.pyplot as plt

st.title("Air Pollution Predictor")

def risk(aqi):
    if aqi <= 50:
        return "Healthy"
    elif aqi <= 100:
        return "Moderate"
    elif aqi <= 200:
        return "Unhealthy"
    else:
        return "Hazardous"

def diseases(r):
    if r == "Healthy":
        return [
            "No major health risk",
            "Air quality is satisfactory"
        ]

    elif r == "Moderate":
        return [
            "Cough",
            "Throat irritation",
            "Eye irritation",
            "Mild breathing discomfort"
        ]

    elif r == "Unhealthy":
        return [
            "Asthma attacks",
            "Bronchitis",
            "Shortness of breath",
            "Chest tightness",
            "Reduced lung function"
        ]

    else:  # Hazardous
        return [
            "Severe lung damage",
            "Heart diseases",
            "Chronic respiratory diseases",
            "Increased risk of stroke",
            "Premature death (long exposure)"
        ]

def calc_aqi(p1,p2,n,s,c):
    return 0.35*p1 + 0.25*p2 + 0.15*n + 0.10*s + 8*c

def pollutant_effect(pollutant):
    effects = {
        "PM2.5": "Deep lung penetration causes lung damage",
        "PM10": "Respiratory irritation and coughing",
        "NO2": "Lung inflammation and asthma",
        "SO2": "Breathing issues and throat irritation",
        "CO": "Reduces oxygen in blood, harmful for heart"
    }
    return effects.get(pollutant, "")

# load files
try:
    model = pickle.load(open("model.pkl","rb"))
    cities = pickle.load(open("city_mapping.pkl","rb"))
    factories = pickle.load(open("factory_mapping.pkl","rb"))
    df = pickle.load(open("training_dataset.pkl","rb"))
except:
    st.error("Train model first")
    st.stop()

city = st.selectbox("Select City", list(cities.keys()))

city_df = df[df["City"]==city]

st.write("Factories:", ", ".join(city_df["Factory_Type"].unique()))

# worst factory
row = city_df.sort_values("AQI",ascending=False).iloc[0]
st.write("Worst Factory:", row["Factory_Type"])

# inputs
pm25 = st.number_input("PM2.5", value=float(row["PM2.5"]))
pm10 = st.number_input("PM10", value=float(row["PM10"]))
no2  = st.number_input("NO2", value=float(row["NO2"]))
so2  = st.number_input("SO2", value=float(row["SO2"]))
co   = st.number_input("CO", value=float(row["CO"]))

if st.button("Analyze"):

    aqi = calc_aqi(pm25,pm10,no2,so2,co)
    r = risk(aqi)

    st.write("AQI:", round(aqi,2))
    st.write("Risk:", r)

    # dominant pollutant (correct logic)
    values = {
        "PM2.5": pm25,
        "PM10": pm10,
        "NO2": no2,
        "SO2": so2,
        "CO": co
    }

    limits = {
        "PM2.5": 30,
        "PM10": 50,
        "NO2": 40,
        "SO2": 20,
        "CO": 1
    }

    harm_scores = {k: values[k] / limits[k] for k in values}
    dominant = max(harm_scores, key=harm_scores.get)

    st.write("Dominant Pollutant:", dominant)
    st.write(f"Effect ({dominant}):", pollutant_effect(dominant))

    # diseases
    st.subheader("Health Effects")
    for d in diseases(r):
        st.write("-", d)

    # green check (fix indentation)
    if aqi<=50 and pm25<=30 and pm10<=50 and no2<=40 and so2<=20 and co<=3:
        st.success("Green City 🌿")
    else:
        st.error("Not Green City ❌")

    # graph (only once)
    fig, ax = plt.subplots()
    ax.bar(["PM2.5","PM10","NO2","SO2","CO"], [pm25,pm10,no2,so2,co])
    st.pyplot(fig)