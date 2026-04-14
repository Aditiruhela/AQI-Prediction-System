import requests
from django.shortcuts import render
import joblib
import numpy as np

# ─────────────────────────────────────
# HOME PAGE
# ─────────────────────────────────────
def home(request):
    return render(request, 'predictor/home.html')


# ─────────────────────────────────────
# AQI + CITY BASED PAGE (existing)
# ─────────────────────────────────────
def predict(request):
    if request.method == "POST":
        city = request.POST.get('city')

        AQICN_TOKEN = "24c1c414f9834857cce598e4fc8e3b36e1b7edfc"
        aqi_url = f"https://api.waqi.info/feed/{city.lower()}/?token={AQICN_TOKEN}"
        aqi_res = requests.get(aqi_url).json()

        if aqi_res['status'] == 'ok':
            real_aqi = aqi_res['data']['aqi']
        else:
            real_aqi = None

        city_coords = {
            "Delhi": (28.6139, 77.2090),
            "Mumbai": (19.0760, 72.8777),
            "Lucknow": (26.8467, 80.9462),
            "Bhopal": (23.2599, 77.4126),
            "Jaipur": (26.9124, 75.7873),
            "Kolkata": (22.5726, 88.3639),
        }

        lat, lon = city_coords.get(city, (None, None))

        pm25 = no2 = so2 = "N/A"

        if lat and lon:
            WEATHER_KEY = "196ec8ac4bb9cd0332a464733295baf4"
            weather_url = f"http://api.openweathermap.org/data/2.5/air_pollution?lat={lat}&lon={lon}&appid={WEATHER_KEY}"

            weather_res = requests.get(weather_url).json()

            pm25 = weather_res['list'][0]['components']['pm2_5']
            no2 = weather_res['list'][0]['components']['no2']
            so2 = weather_res['list'][0]['components']['so2']

        return render(request, 'predictor/predict.html', {
            'city': city,
            'aqi': real_aqi,
            'pm25': pm25,
            'no2': no2,
            'so2': so2,
        })

    return render(request, 'predictor/predict.html')


# ─────────────────────────────────────
# 🧠 NEW: DISEASE PREDICTION (ML PAGE)
# ─────────────────────────────────────
def disease(request):
    prediction = None
    risk_level = None
    reason = None
    pollutants = []

    if request.method == "POST":
        aqi = float(request.POST.get("aqi"))
        pm25 = float(request.POST.get("pm25"))
        pm10 = float(request.POST.get("pm10"))
        no2 = float(request.POST.get("no2"))
        co = float(request.POST.get("co"))
        so2 = float(request.POST.get("so2"))

        # ── SIMPLE LOGIC (ML replace later) ──
        if aqi > 200 or pm25 > 150:
            prediction = "Severe Asthma / Lung Disease"
            risk_level = "High"
            reason = "High PM2.5 + AQI causes deep lung inflammation"
            pollutants = ["PM2.5", "AQI", "NO2"]

        elif aqi > 100:
            prediction = "Respiratory Infection Risk"
            risk_level = "Medium"
            reason = "Moderate pollution affects airways and breathing"
            pollutants = ["PM10", "NO2"]

        else:
            prediction = "Normal Health Condition"
            risk_level = "Low"
            reason = "Air quality is within safe limits"
            pollutants = ["Low Pollution"]

    return render(request, 'predictor/disease.html', {
        "prediction": prediction,
        "risk_level": risk_level,
        "reason": reason,
        "pollutants": pollutants
    })
#   ==================================================================================
# ML PART

