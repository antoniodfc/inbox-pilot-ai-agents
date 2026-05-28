"""Configuration — chargée depuis le fichier .env."""

import os
import sys
from dotenv import load_dotenv

load_dotenv()


def _require(key: str) -> str:
    """Retourne la valeur d'une variable d'env obligatoire, quitte si absente."""
    val = os.getenv(key, "").strip()
    if not val:
        print(f"[ERREUR] Variable d'environnement manquante : {key}", file=sys.stderr)
        print(f"         Copie .env.example vers .env et remplis les valeurs.", file=sys.stderr)
        sys.exit(1)
    return val


class Config:
    # DeepSeek (API compatible OpenAI)
    DEEPSEEK_API_KEY = _require("DEEPSEEK_API_KEY")
    DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")

    # Gmail
    GMAIL_ADDRESS = _require("GMAIL_ADDRESS")
    GMAIL_APP_PASSWORD = _require("GMAIL_APP_PASSWORD")
    GMAIL_IMAP_SERVER = os.getenv("GMAIL_IMAP_SERVER", "imap.gmail.com")
    GMAIL_SMTP_SERVER = os.getenv("GMAIL_SMTP_SERVER", "smtp.gmail.com")

    # Telegram
    TELEGRAM_BOT_TOKEN = _require("TELEGRAM_BOT_TOKEN")

    @staticmethod
    def get_telegram_chat_id() -> int:
        raw = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if not raw or not raw.lstrip("-").isdigit():
            print("[ERREUR] TELEGRAM_CHAT_ID manquant ou invalide.", file=sys.stderr)
            print("         Obtiens ton chat ID via @userinfobot sur Telegram.", file=sys.stderr)
            sys.exit(1)
        return int(raw)

    TELEGRAM_CHAT_ID: int = 0  # initialisé dans __init_subclass__ ci-dessous

    # Google Calendar (optionnel)
    GOOGLE_CREDENTIALS_PATH = os.getenv("GOOGLE_CREDENTIALS_PATH", "./credentials.json")
    GOOGLE_CALENDAR_ID = os.getenv("GOOGLE_CALENDAR_ID", "primary")

    # Redis
    REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

    # Dashboard web
    DASHBOARD_SECRET = os.getenv("DASHBOARD_SECRET", "")

    # Paramètres agent
    POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "30"))
    FOLLOWUP_DAYS = int(os.getenv("FOLLOWUP_DAYS", "7"))

    # Profil — chargé depuis .env, sans données personnelles dans le code
    PROFILE = {
        "name":               os.getenv("PROFILE_NAME", "Votre Nom"),
        "title":              os.getenv("PROFILE_TITLE", "DevOps Engineer - Freelance"),
        "email":              os.getenv("PROFILE_EMAIL", os.getenv("GMAIL_ADDRESS", "")),
        "skills":             os.getenv("PROFILE_SKILLS", "Kubernetes, Docker, Terraform, AWS"),
        "experience_summary": os.getenv("PROFILE_EXPERIENCE", "Expérience DevOps."),
        "languages":          os.getenv("PROFILE_LANGUAGES", "Français, Anglais"),
    }


# Résolution différée du TELEGRAM_CHAT_ID pour que _require soit appelé au runtime
Config.TELEGRAM_CHAT_ID = Config.get_telegram_chat_id()
