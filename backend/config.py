"""
Configuration for Nativity.ai, loaded from environment variables.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load the first .env that exists: backend/.env, repo-root .env, then CWD.
_config_dir = Path(__file__).resolve().parent
for _env_path in (_config_dir / ".env", _config_dir.parent / ".env", Path.cwd() / ".env"):
    if _env_path.exists():
        load_dotenv(dotenv_path=str(_env_path), override=True)
        break


# Supported target languages: code -> display names, edge-tts voices, and a
# style note telling Gemini how people actually speak the language (everyday,
# not textbook). Every other module reads languages from here, so adding one
# is a one-entry change.
LANGUAGES: dict[str, dict] = {
    "hindi": {
        "name": "Hindi", "native": "हिंदी",
        "voices": {"male": "hi-IN-MadhurNeural", "female": "hi-IN-SwaraNeural"},
        "style": "everyday Hindustani as Hindi YouTubers speak, not Sanskrit-heavy textbook Hindi. "
                 "Prefer the common word: ज़रूरी, not आवश्यक; इस्तेमाल करें, not प्रयोग करें; मदद, not सहायता; "
                 "शुरू, not आरंभ; सवाल, not प्रश्न.",
    },
    "tamil": {
        "name": "Tamil", "native": "தமிழ்",
        "voices": {"male": "ta-IN-ValluvarNeural", "female": "ta-IN-PallaviNeural"},
        "style": "simple modern Tamil as Tamil YouTubers and TV hosts speak, not literary or pure-Tamil "
                 "coinages nobody says. Light spoken forms are fine (இருக்கு for இருக்கிறது).",
    },
    "bengali": {
        "name": "Bengali", "native": "বাংলা",
        "voices": {"male": "bn-IN-BashkarNeural", "female": "bn-IN-TanishaaNeural"},
        "style": "everyday cholito Bengali, never the old sadhu style (করছি, not করিতেছি; তারা, not তাহারা), "
                 "and common words over Sanskrit-heavy ones.",
    },
    "telugu": {
        "name": "Telugu", "native": "తెలుగు",
        "voices": {"male": "te-IN-MohanNeural", "female": "te-IN-ShrutiNeural"},
        "style": "everyday spoken Telugu (vaaduka bhasha) as Telugu YouTubers speak, not bookish granthika Telugu.",
    },
    "marathi": {
        "name": "Marathi", "native": "मराठी",
        "voices": {"male": "mr-IN-ManoharNeural", "female": "mr-IN-AarohiNeural"},
        "style": "everyday spoken Marathi as Marathi YouTubers speak, not formal Sanskrit-heavy Marathi.",
    },
    "gujarati": {
        "name": "Gujarati", "native": "ગુજરાતી",
        "voices": {"male": "gu-IN-NiranjanNeural", "female": "gu-IN-DhwaniNeural"},
        "style": "everyday spoken Gujarati as Gujarati creators speak, not formal or literary Gujarati.",
    },
    "kannada": {
        "name": "Kannada", "native": "ಕನ್ನಡ",
        "voices": {"male": "kn-IN-GaganNeural", "female": "kn-IN-SapnaNeural"},
        "style": "everyday spoken Kannada as Kannada YouTubers speak, not old or literary Kannada.",
    },
    "malayalam": {
        "name": "Malayalam", "native": "മലയാളം",
        "voices": {"male": "ml-IN-MidhunNeural", "female": "ml-IN-SobhanaNeural"},
        "style": "everyday spoken Malayalam as Malayali YouTubers speak, not heavily Sanskritised literary Malayalam.",
    },
    "urdu": {
        "name": "Urdu", "native": "اردو",
        "voices": {"male": "ur-IN-SalmanNeural", "female": "ur-IN-GulNeural"},
        "style": "everyday spoken Urdu (Hindustani) in Urdu script, not heavily Persian or Arabic literary vocabulary.",
    },
}


def language_style(code: str) -> str:
    """How people actually speak the language, for Gemini's prompts."""
    return LANGUAGES.get(code, {}).get("style", "everyday spoken language, not formal or literary")


def language_display(code: str) -> str:
    """'hindi' -> 'Hindi (हिंदी)'. Unknown codes are returned unchanged."""
    lang = LANGUAGES.get(code)
    return f"{lang['name']} ({lang['native']})" if lang else code


def _csv(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings:
    """Application settings loaded from environment variables."""

    # Google Gemini
    GOOGLE_API_KEY: str = os.getenv("GOOGLE_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    # Tried in order when the main model is overloaded or out of quota
    # (each model has its own quota on the free tier).
    GEMINI_FALLBACK_MODELS: list[str] = _csv(os.getenv(
        "GEMINI_FALLBACK_MODELS", "gemini-3.5-flash-lite,gemini-2.5-flash-lite,gemini-3.8-flash",
    ))

    # Cloudflare R2 (S3-compatible storage)
    R2_ACCOUNT_ID: str = os.getenv("R2_ACCOUNT_ID", "")
    R2_ACCESS_KEY_ID: str = os.getenv("R2_ACCESS_KEY_ID", "")
    R2_SECRET_ACCESS_KEY: str = os.getenv("R2_SECRET_ACCESS_KEY", "")
    R2_BUCKET_NAME: str = os.getenv("R2_BUCKET_NAME", "")
    R2_PUBLIC_URL: str = os.getenv("R2_PUBLIC_URL", "")  # e.g. https://pub-xxx.r2.dev

    # PostgreSQL (Supabase)
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")

    # Redis (optional job-status cache; Postgres is the source of truth)
    REDIS_URL: str = os.getenv("REDIS_URL", "")

    # Clerk authentication
    CLERK_ISSUER_URL: str = os.getenv("CLERK_ISSUER_URL", "")

    # Browser origins allowed to call the API (comma-separated)
    CORS_ORIGINS: list[str] = _csv(os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,https://nativity-ai.vercel.app",
    ))

    SUPPORTED_LANGUAGES: list[str] = list(LANGUAGES)

    def validate(self) -> dict:
        """Report which required settings are missing."""
        required = {
            "GOOGLE_API_KEY": self.GOOGLE_API_KEY,
            "R2_ACCOUNT_ID": self.R2_ACCOUNT_ID,
            "R2_ACCESS_KEY_ID": self.R2_ACCESS_KEY_ID,
            "R2_BUCKET_NAME": self.R2_BUCKET_NAME,
            "R2_PUBLIC_URL": self.R2_PUBLIC_URL,
            "DATABASE_URL": self.DATABASE_URL,
            "CLERK_ISSUER_URL": self.CLERK_ISSUER_URL,
        }
        issues = [f"{name} is not set" for name, value in required.items() if not value]
        return {"valid": not issues, "issues": issues}


settings = Settings()
