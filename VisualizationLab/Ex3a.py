import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

data_file = Path(__file__).with_name("Trips from area 8.json")
with data_file.open(encoding="utf-8") as file:
    trips = json.load(file)

trips_data = pd.DataFrame(trips).dropna()
trips_data = trips_data.assign(tips=pd.to_numeric(trips_data["tips"]))
tips_by_payment_method = trips_data.groupby("payment_type")["tips"].sum()

plt.bar(tips_by_payment_method.index, tips_by_payment_method.values)
plt.title("Total Tips by Payment Method")
plt.xlabel("Payment method")
plt.ylabel("Sum of tips ($)")
plt.show()