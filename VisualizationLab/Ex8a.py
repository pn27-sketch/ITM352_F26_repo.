from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

data_file = Path(__file__).with_name("taxi trips Fri 7_7_2017.csv")
trips = pd.read_csv(data_file)

trips_by_area = pd.crosstab(
    trips["pickup_community_area"],
    trips["dropoff_community_area"],
)

plt.figure(figsize=(14, 10))
sns.heatmap(trips_by_area, cmap="YlOrRd", cbar_kws={"label": "Number of trips"})
plt.title("Taxi Trips by Pickup and Dropoff Community Area")
plt.xlabel("Dropoff community area")
plt.ylabel("Pickup community area")
plt.xticks(rotation=90)
plt.yticks(rotation=0)
plt.tight_layout()
plt.show()