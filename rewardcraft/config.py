"""
RewardCraft AI — application configuration.

Reads settings from environment variables (or a local .env file via python-dotenv).
The .env file must never be committed to version control.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the same directory as this file (the rewardcraft/ package root).
_env_path = Path(__file__).parent / ".env"
load_dotenv(dotenv_path=_env_path, override=False)

# --- Gemini AI (optional) ---
# Set GEMINI_API_KEY in .env to enable Gemini suggestions.
# Leave unset (or empty) to use the rule-based engine exclusively.
GEMINI_API_KEY: str | None = os.getenv("GEMINI_API_KEY") or None

# Model name — override via GEMINI_MODEL env var.
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

# Request timeout in seconds — override via GEMINI_TIMEOUT_SECONDS env var.
_timeout_raw = os.getenv("GEMINI_TIMEOUT_SECONDS", "8")
try:
    GEMINI_TIMEOUT_SECONDS: int = int(_timeout_raw)
except ValueError:
    GEMINI_TIMEOUT_SECONDS = 8

# --- Database ---
# Path to the SQLite database file.
DB_PATH: str = os.getenv("DB_PATH") or str(Path(__file__).parent / "rewardcraft.db")
