import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

data_file = Path(__file__).with_name("Trips from area 8.json")
with data_file.open(encoding="utf-8") as file:
    trips = json.load(file)

fare_miles_data = pd.DataFrame(trips)[["fare", "trip_miles"]].dropna()
fare_miles_data = fare_miles_data.apply(pd.to_numeric)

nonzero_mile_trips = fare_miles_data[fare_miles_data["trip_miles"] != 0]
filtered_trips = nonzero_mile_trips[nonzero_mile_trips["trip_miles"] >= 2]

plt.scatter(filtered_trips["fare"], filtered_trips["trip_miles"], alpha=0.6)
plt.title("Fare and Trip Miles (Trips at Least 2 Miles)")
plt.xlabel("Fare ($)")
plt.ylabel("Trip miles")
plt.tight_layout()
plt.savefig(Path(__file__).with_name("FaresXmiles.png"), dpi=300)
plt.show()