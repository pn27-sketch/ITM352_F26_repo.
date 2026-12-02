import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

data_file = Path(__file__).with_name("Trips_Fri07072017T4 trip_miles gt1.json")
with data_file.open(encoding="utf-8") as file:
    trips = json.load(file)

fare_tip_data = pd.DataFrame(trips)[["fare", "tips"]].dropna()
fare_tip_data = fare_tip_data.apply(pd.to_numeric)

plt.scatter(fare_tip_data["fare"], fare_tip_data["tips"], alpha=0.6)
plt.title("Taxi Fares and Tips")
plt.xlabel("Fare ($)")
plt.ylabel("Tips ($)")
plt.show()