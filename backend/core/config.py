import os
from pathlib import Path
from dotenv import load_dotenv


BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

# Application configuration
USER_TIMEOUT = int(os.getenv("USER_TIMEOUT", "600"))

# Firebase configuration
FIREBASE_CREDENTIALS_PATH = BASE_DIR / os.getenv(
    "FIREBASE_CREDENTIALS_PATH",
    "serviceAccountKey.json"
)

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# CORS configuration
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if origin.strip()
]

# WhatsApp configuration
WHAPI_BASE_URL = os.getenv(
    "WHAPI_BASE_URL",
    "https://gate.whapi.cloud"
).rstrip("/")

WHAPI_TIMEOUT = float(os.getenv("WHAPI_TIMEOUT", "20"))


def get_whapi_token():
    return os.getenv("WHAPI_TOKEN")


def get_my_whatsapp_number():
    number = os.getenv("MY_WHATSAPP_NUMBER")

    if not number:
        raise ValueError("MY_WHATSAPP_NUMBER is not configured")

    return number

def get_database_url():
    database_url = os.getenv("DATABASE_URL")

    if not database_url:
        raise ValueError("DATABASE_URL is not configured")

    return database_url