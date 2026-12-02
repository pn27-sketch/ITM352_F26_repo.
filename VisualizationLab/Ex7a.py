import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
from mpl_toolkits.mplot3d import Axes3D

data_file = Path(__file__).with_name("Trips from area 8.json")
with data_file.open(encoding="utf-8") as file:
    trips = json.load(file)

plot_data = pd.DataFrame(trips)[
    ["fare", "trip_miles", "dropoff_community_area"]
].dropna()
plot_data = plot_data.apply(pd.to_numeric)

figure = plt.figure()
axis = figure.add_subplot(111, projection="3d")
axis.scatter(
    plot_data["fare"],
    plot_data["trip_miles"],
    plot_data["dropoff_community_area"],
    alpha=0.6,
)
axis.set_title("Taxi Fares, Trip Miles, and Dropoff Area")
axis.set_xlabel("Fare ($)")
axis.set_ylabel("Trip miles")
axis.set_zlabel("Dropoff community area")

plt.show()