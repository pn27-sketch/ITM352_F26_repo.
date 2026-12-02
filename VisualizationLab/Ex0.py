import importlib.util

packages = ["scipy", "statsmodels", "matplotlib"]

for package in packages:
    if importlib.util.find_spec(package):
        print(f"{package} is installed.")
    else:
        print(f"{package} is NOT installed.")