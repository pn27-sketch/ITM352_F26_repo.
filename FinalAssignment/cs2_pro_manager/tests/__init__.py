"""Tests. A fast password hash keeps the suite quick; production uses scrypt."""
from cs2pm import auth

auth.HASH_METHOD = "pbkdf2:sha256:1000"
