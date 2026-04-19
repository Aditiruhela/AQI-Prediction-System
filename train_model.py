import streamlit as st
import pandas as pd
import pickle
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier

st.title("Train Model")

def get_risk(aqi):
    if aqi <= 50:
        return "Healthy"
    elif aqi <= 100:
        return "Moderate"
    elif aqi <= 200:
        return "Unhealthy"
    else:
        return "Hazardous"

file = st.file_uploader("Upload Dataset", type=["csv"])

if file:
    df = pd.read_csv(file)

    # rename columns (simple)
    df.columns = df.columns.str.strip()
    df.rename(columns={
        "city": "City",
        "factory": "Factory_Type",
        "aqi": "AQI",
        "pm25": "PM2.5",
        "pm10": "PM10",
        "no2": "NO2",
        "so2": "SO2",
        "co": "CO"
    }, inplace=True)

    st.write(df.head())

    needed = ["City","Factory_Type","AQI","PM2.5","PM10","NO2","SO2","CO"]

    if all(col in df.columns for col in needed):

        df = df[needed].dropna()
        df["Risk"] = df["AQI"].apply(get_risk)

        st.write("Rows:", len(df))

        if st.button("Train Model"):

            # encoding
            cities = {c:i for i,c in enumerate(df["City"].unique())}
            factories = {f:i for i,f in enumerate(df["Factory_Type"].unique())}

            df["City_Code"] = df["City"].map(cities)
            df["Factory_Code"] = df["Factory_Type"].map(factories)

            X = df[["City_Code","Factory_Code","AQI","PM2.5","PM10","NO2","SO2","CO"]]
            y = df["Risk"]

            X_train,X_test,y_train,y_test = train_test_split(X,y,test_size=0.2)

            model = RandomForestClassifier()
            model.fit(X_train,y_train)

            # save
            pickle.dump(model, open("model.pkl","wb"))
            pickle.dump(cities, open("city_mapping.pkl","wb"))
            pickle.dump(factories, open("factory_mapping.pkl","wb"))
            pickle.dump(df, open("training_dataset.pkl","wb"))

            st.success("Model Trained ✅")

    else:
        st.error("Dataset columns missing")