"""Central settings for CS2 Pro Manager.

Secrets (API keys, contact email) are read from environment variables and are
never stored in code or in the database.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"


def load_dotenv(path):
    """Load KEY=value lines from a .env file into os.environ (never overriding real variables).

    Returns the names that were loaded. Supports comments (#) and optional quotes.
    There is no variable expansion, and the file must never be committed to Git.
    """
    loaded = []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, OSError):
        return loaded
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        name, value = name.strip().removeprefix("export ").strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if name.isidentifier() and value and name not in os.environ:
            os.environ[name] = value
            loaded.append(name)
    return loaded


load_dotenv(BASE_DIR / ".env")      # must run before the settings below read the environment

DB_PATH = Path(os.environ.get("CS2PM_DB", BASE_DIR / "instance" / "cs2pm.db"))

# If unset, a random key is created once and saved to instance/secret_key so logins survive restarts.
SECRET_KEY = os.environ.get("CS2PM_SECRET_KEY")

MAX_UPLOAD_BYTES = 2 * 1024 * 1024      # reject CSV uploads larger than 2 MB
MAX_IMPORT_ROWS = 50_000

# Valve rotates the competitive pool, so both lists are configuration, not schema.
#   ACTIVE_POOL: the maps in play now. Charts and pick/ban suggestions use only these.
#   MAP_POOL:    every map accepted when importing results, including retired ones, so older data still loads.
# Pool since Premier Season 5 (8 July 2026): Cache replaced Overpass. Override with CS2PM_ACTIVE_POOL / CS2PM_MAP_POOL.
_DEFAULT_ACTIVE = "Ancient,Anubis,Cache,Dust2,Inferno,Mirage,Nuke"
_DEFAULT_HISTORY = "Ancient,Anubis,Cache,Dust2,Inferno,Mirage,Nuke,Overpass,Train"
_csv = lambda name, default: tuple(m.strip() for m in os.environ.get(name, default).split(",") if m.strip())
ACTIVE_POOL = _csv("CS2PM_ACTIVE_POOL", _DEFAULT_ACTIVE)
MAP_POOL = _csv("CS2PM_MAP_POOL", _DEFAULT_HISTORY)
MAP_POOL += tuple(m for m in ACTIVE_POOL if m not in MAP_POOL)      # an active map must always be importable

# Statistics settings
DEFAULT_WINDOW = 30      # maps compared before / after a roster change
MIN_SAMPLE = 10          # below this on either side we refuse to draw a conclusion
LIMITED_SAMPLE = 20      # below this we warn that results are fragile
MAP_MIN_SAMPLE = 4       # per-map sample needed before a veto edge is trusted
CI_Z = 1.96              # 95% confidence interval
CI_LEVEL_PCT = 95

# Optional web scraping (Liquipedia). Their API terms require an identifying
# User-Agent and strict rate limits; check https://liquipedia.net/api-terms-of-use
SCRAPER_CONTACT = os.environ.get("CS2PM_SCRAPER_CONTACT")   # e.g. you@hawaii.edu
LIQUIPEDIA_API = "https://liquipedia.net/counterstrike/api.php"
SCRAPE_ALLOWED_HOSTS = {"liquipedia.net"}
SCRAPE_MIN_INTERVAL_SECONDS = 30        # parse requests: at most one per 30 s
SCRAPE_CACHE_TTL_HOURS = 24
SCRAPE_TIMEOUT_SECONDS = 15
SCRAPE_MAX_BYTES = 3 * 1024 * 1024

# Optional LLM report writer. The key comes from ANTHROPIC_API_KEY.
LLM_MODEL = os.environ.get("CS2PM_MODEL", "claude-sonnet-5-5")

# Cito CS2 API (https://citoapi.com/docs/api/cs2/). The key is read from CITO_API_KEY.
CITO_BASE_URL = "https://api.citoapi.com/api/v1"
API_TIMEOUT_SECONDS = 20
API_MAX_BYTES = 5 * 1024 * 1024
API_DEFAULT_MAX_REQUESTS = 25     # per sync; the free plan allows 500 requests a month
