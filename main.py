import os
import re
import time
import imaplib
import smtplib
import email
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from datetime import datetime, timedelta, time as dtime
import zoneinfo
import json
import google.genai as genai

# Optional file locking fallback
try:
    from filelock import FileLock
    HAS_FILELOCK = True
except ImportError:
    HAS_FILELOCK = False

# --- Configuration & Envs ---
TZ_NAME = os.environ.get("TZ", "America/Toronto")
LOCAL_TZ = zoneinfo.ZoneInfo(TZ_NAME)

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

EMAIL_USER = os.environ.get("EMAIL_USER")
EMAIL_PASS = os.environ.get("EMAIL_PASS")

IMAP_SERVER = os.environ.get("IMAP_SERVER", "imap.gmail.com")

SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", 587))

OBSIDIAN_TASKS_PATH = os.environ.get(
    "OBSIDIAN_TASKS_PATH",
    "/obsidian/Tasks.md"
)

client = genai.Client(api_key=GEMINI_API_KEY)
