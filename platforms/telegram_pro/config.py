import html as html_lib
import os
from dotenv import load_dotenv
from security import mask_secret


def esc_tg(val) -> str:
    """Escapes untrusted text for Telegram parse_mode='HTML'."""
    return html_lib.escape(str(val or ""), quote=True)


def safe_tg_href(url) -> str:
    """Validates http(s) scheme and HTML-escapes URL for Telegram <a href='...'>."""
    s = str(url or "").strip()
    if s.lower().startswith(("http://", "https://")) and "\n" not in s and "\r" not in s:
        return html_lib.escape(s, quote=True)
    return ""

# Ensure .env is loaded
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# The central gateway bot token
TELEGRAM_PRO_BOT_TOKEN = (
    os.getenv("TELEGRAM_PRO_BOT_TOKEN")
    or os.getenv("TELEGRAM_BOT_TOKEN")
    or os.getenv("ELEGRAM_BOT_TOKEN")
    or ""
).strip()

# Default pricing tiers per month (in USD or Telegram Stars)
# 1 Telegram Star = $0.02, so 500 Stars = $10, 750 Stars = $15
NICHE_CATALOG = {
    "AI_RESEARCH": {
        "title": "AI & Foundation Models",
        "description": "Daily early-access arXiv papers, Hugging Face models, and AI infra alerts.",
        "price_usd": 15,
        "stars": 750,
        "channel_id": os.getenv("TELEGRAM_CHANNEL_AI", ""),
        "invite_link": ""
    },
    "CYBER_SECURITY": {
        "title": "Cybersecurity & Zero-Days",
        "description": "Real-time CVE advisories, zero-day exploits, and security architecture updates.",
        "price_usd": 15,
        "stars": 750,
        "channel_id": os.getenv("TELEGRAM_CHANNEL_SECURITY", ""),
        "invite_link": ""
    },
    "DEEPTECH_SPACE": {
        "title": "SpaceTech & DeepTech",
        "description": "Commercial space missions, quantum compute breakthroughs, and robotics milestones.",
        "price_usd": 12,
        "stars": 600,
        "channel_id": os.getenv("TELEGRAM_CHANNEL_SPACE", ""),
        "invite_link": ""
    },
    "DEV_INFRA": {
        "title": "Dev & Cloud Infrastructure",
        "description": "Surging open-source GitHub repos, Hacker News discussions, and cloud architecture.",
        "price_usd": 12,
        "stars": 600,
        "channel_id": os.getenv("TELEGRAM_CHANNEL_DEV", ""),
        "invite_link": ""
    },
    "STARTUPS_VENTURE": {
        "title": "Startups & Venture Capital",
        "description": "Seed/Series A-C funding rounds, tech M&A, and market valuation reports.",
        "price_usd": 15,
        "stars": 750,
        "channel_id": os.getenv("TELEGRAM_CHANNEL_STARTUPS", ""),
        "invite_link": ""
    },
    "ALL_ACCESS": {
        "title": "All-Access VIP Master Pass",
        "description": "Unrestricted access to all 5 intelligence feeds + weekly B2B dossier.",
        "price_usd": 29,
        "stars": 500,
        "channel_id": (os.getenv("TELEGRAM_CHANNEL_VIP") or os.getenv("TELEGRAM_VIP_CHANNEL_ID") or "").strip(),
        "invite_link": ""
    }
}


def get_channel_for_category(category: str) -> str:
    """Maps taxonomy category to the appropriate private Telegram channel with guaranteed fallback."""
    cat_lower = (category or "").lower()
    if any(k in cat_lower for k in ["ai", "model", "neural", "llm"]):
        return NICHE_CATALOG["AI_RESEARCH"]["channel_id"]
    elif any(k in cat_lower for k in ["security", "hack", "exploit", "cve", "cyber"]):
        return NICHE_CATALOG["CYBER_SECURITY"]["channel_id"]
    elif any(k in cat_lower for k in ["space", "quantum", "deep", "astronomy", "energy", "clean"]):
        return NICHE_CATALOG["DEEPTECH_SPACE"]["channel_id"]
    elif any(k in cat_lower for k in ["dev", "cloud", "culture", "hardware", "gadget", "silicon"]):
        return NICHE_CATALOG["DEV_INFRA"]["channel_id"]
    elif any(k in cat_lower for k in ["startup", "business", "funding", "crypto", "web3"]):
        return NICHE_CATALOG["STARTUPS_VENTURE"]["channel_id"]
    return NICHE_CATALOG["ALL_ACCESS"]["channel_id"]
