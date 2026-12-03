import os
import zoneinfo
import google.genai as genai

try:
    from filelock import FileLock
    HAS_FILELOCK = True
except ImportError:
    HAS_FILELOCK = False
    FileLock = None

TZ_NAME = os.environ.get("TZ", "America/Toronto")
LOCAL_TZ = zoneinfo.ZoneInfo(TZ_NAME)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

EMAIL_USER = os.environ.get("EMAIL_USER")
EMAIL_PASS = os.environ.get("EMAIL_PASS")

IMAP_SERVER = os.environ.get("IMAP_SERVER", "imap.gmail.com")
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))

OBSIDIAN_TASKS_PATH = os.environ.get("OBSIDIAN_TASKS_PATH", "/obsidian/Tasks.md")

# Optional comma- or semicolon-separated allowlist for all incoming email interactions.
# Configure ALLOWED_EMAILS in the deployment environment.
_allowed_raw = os.environ.get("ALLOWED_EMAILS", "")
ALLOWED_EMAILS = {
    address.strip().casefold()
    for address in _allowed_raw.replace(";", ",").split(",")
    if address.strip()
}

client = genai.Client(api_key=GEMINI_API_KEY)
