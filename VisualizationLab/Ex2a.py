import json
from pathlib import Path

import matplotlib.pyplot as plt

data_file = Path(__file__).with_name("Trips from area 8.json")
with data_file.open(encoding="utf-8") as file:
    trips = json.load(file)

trip_miles = [float(trip["trip_miles"]) for trip in trips]

plt.hist(trip_miles, bins=20, edgecolor="black")
plt.title("Trip Miles from Area 8")
plt.xlabel("Trip miles")
plt.ylabel("Frequency")
plt.show()