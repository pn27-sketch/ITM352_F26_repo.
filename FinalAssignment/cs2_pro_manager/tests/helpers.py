"""Small builders shared by the tests."""
import pandas as pd


def long_rows(team, opponent, start, results, map_name="Mirage", id_prefix="M"):
    """Team-centric rows: one per map, `results` is a list of 1 (win) / 0 (loss)."""
    rows = []
    for i, won in enumerate(results):
        rows.append({"match_id": f"{id_prefix}{team[:2]}{i:03d}",
                     "played_on": pd.Timestamp(start) + pd.Timedelta(days=i),
                     "map_name": map_name, "team": team, "opponent": opponent,
                     "rounds_for": 13 if won else 6, "rounds_against": 6 if won else 13,
                     "won": int(won)})
    return pd.DataFrame(rows)


def changes(*items):
    """items: (team, 'YYYY-MM-DD')"""
    return pd.DataFrame([{"team": t, "changed_on": pd.Timestamp(d), "players_in": "newguy",
                          "players_out": "oldguy"} for t, d in items],
                        columns=["team", "changed_on", "players_in", "players_out"])


# ---- login helpers shared by the web tests
import re
from contextlib import closing

from cs2pm import auth, db

ADMIN_PW = "correct-horse-battery"
VIEWER_PW = "another-long-passphrase"


def make_user(app, username, password, role):
    with closing(db.connect(app.config["DB_PATH"])) as conn:
        auth.create_user(conn, username, password, role)


def csrf_from(html):
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(client, username="admin", password=ADMIN_PW, **extra):
    token = csrf_from(client.get("/login").get_data(as_text=True))
    return client.post("/login", data={"csrf_token": token, "username": username, "password": password, **extra})


def logged_in_client(app, username="admin", password=ADMIN_PW, role="admin"):
    make_user(app, username, password, role)
    client = app.test_client()
    assert login(client, username, password).status_code == 302
    return client


def load_league(app):
    """Fill a test app's database with the synthetic test league."""
    from tests import league
    with closing(db.connect(app.config["DB_PATH"])) as conn:
        league.load_league(conn)
