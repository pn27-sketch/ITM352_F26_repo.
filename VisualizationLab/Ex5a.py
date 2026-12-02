import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

data_file = Path(__file__).with_name("Trips from area 8.json")
with data_file.open(encoding="utf-8") as file:
    trips = json.load(file)

fare_miles_data = pd.DataFrame(trips)[["fare", "trip_miles"]].dropna()
fare_miles_data = fare_miles_data.apply(pd.to_numeric)

plt.figure()
plt.scatter(fare_miles_data["fare"], fare_miles_data["trip_miles"])
plt.title("Fare and Trip Miles (plt.scatter)")
plt.xlabel("Fare ($)")
plt.ylabel("Trip miles")

plt.figure()
plt.plot(
    fare_miles_data["fare"],
    fare_miles_data["trip_miles"],
    linestyle="none",
    marker=".",
)
plt.title("Fare and Trip Miles (plt.plot)")
plt.xlabel("Fare ($)")
plt.ylabel("Trip miles")

plt.figure()
plt.plot(
    fare_miles_data["fare"],
    fare_miles_data["trip_miles"],
    linestyle="none",
    marker="v",
    color="cyan",
    alpha=0.2,
)
plt.title("Fare and Trip Miles (styled)")
plt.xlabel("Fare ($)")
plt.ylabel("Trip miles")

plt.show()