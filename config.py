import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.getenv("EXTROVERTNERD_DATA_DIR", "").strip() or os.path.join(BASE_DIR, "data")
POSTS_DIR = os.getenv("EXTROVERTNERD_POSTS_DIR", "").strip() or os.path.join(BASE_DIR, "instagram_posts")
DOWNLOAD_DIR = os.getenv("EXTROVERTNERD_DOWNLOAD_DIR", "").strip() or os.path.join(BASE_DIR, "downloads")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(POSTS_DIR, exist_ok=True)
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

PAGE_HANDLE = "@extrovernerd"
TRENDS_RSS_INDIA = "https://trends.google.com/trends/trendingsearches/daily/rss?geo=IN"

# ============================================================
#  TECH-ONLY, MASS-AUDIENCE RSS FEEDS
#  Every feed below returns high-resolution lead images in
#  its RSS <enclosure> or <media:content> tag — Instagram-ready.
#  Removed: INDIA_POLICY, GEOPOLITICS (off-brand for tech page)
# ============================================================
GENRE_FEEDS = {
    "AI_TECH": [
        "https://techcrunch.com/category/artificial-intelligence/feed/",
        "https://venturebeat.com/category/ai/feed/",
        "https://theverge.com/rss/ai-artificial-intelligence/index.xml",
        "https://www.artificialintelligence-news.com/feed/",
        "https://www.marktechpost.com/feed/",
        "https://news.mit.edu/rss/topic/artificial-intelligence2",
        "https://openai.com/blog/rss.xml",
        "https://blog.google/technology/ai/rss/",
        "https://huggingface.co/blog/feed.xml",
        "https://deepmind.google/blog/rss.xml"
    ],
    "GADGETS_HARDWARE": [
        "https://www.theverge.com/rss/index.xml",
        "https://arstechnica.com/gadgets/feed/",
        "https://www.engadget.com/rss.xml",
        "https://www.tomshardware.com/feeds/all",
        "https://semiwiki.com/feed/",
        "https://semiengineering.com/feed/",
        "https://9to5mac.com/feed/",
        "https://9to5google.com/feed/",
        "https://www.gsmarena.com/rss-news-reviews.php3"
    ],
    "DEV_SECURITY": [
        "https://unit42.paloaltonetworks.com/feed/",
        "https://www.cisa.gov/cybersecurity-advisories/all.xml",
        "https://thehackernews.com/feeds/posts/default",
        "https://www.bleepingcomputer.com/feed/",
        "https://blog.talosintelligence.com/rss/",
        "https://feeds.feedburner.com/eset/blog",
        "https://www.darkreading.com/rss.xml",
        "https://venturebeat.com/category/security/feed/",
        "https://krebsonsecurity.com/feed/",
        "https://securityaffairs.com/feed"
    ],
    "CLOUD_DEVOPS_INFRA": [
        "https://blog.cloudflare.com/rss/",
        "https://engineering.fb.com/feed/",
        "https://netflixtechblog.com/feed",
        "https://github.blog/feed/",
        "https://dev.to/feed"
    ],
    "SPACE_DEEPTECH": [
        "https://spacenews.com/feed/",
        "https://quantumzeitgeist.com/feed/",
        "https://www.universetoday.com/feed/",
        "https://www.nasa.gov/rss/dyn/breaking_news.rss",
        "https://phys.org/rss-feed/space-news/",
        "https://www.space.com/feeds/all",
        "https://arstechnica.com/science/feed/"
    ],
    "CLEANTECH_ENERGY": [
        "https://electrek.co/feed/",
        "https://cleantechnica.com/feed/",
        "https://www.canarymedia.com/rss.xml"
    ],
    "GAMING_ESPORTS": [
        "https://feeds.feedburner.com/ign/news",
        "https://www.polygon.com/rss/index.xml",
        "https://www.gamespot.com/feeds/news/",
        "https://www.pcgamer.com/rss/"
    ],
    "INTERNET_CULTURE": [
        "https://mashable.com/feed",
        "https://knowyourmeme.com/newsfeed.rss",
        "https://www.dailydot.com/feed/"
    ],
    "BUSINESS_STARTUPS": [
        "https://techcrunch.com/category/startups/feed/",
        "https://inc42.com/feed/",
        "https://yourstory.com/feed",
        "https://news.crunchbase.com/feed/",
        "https://sifted.eu/feed"
    ],
    "CRYPTO_WEB3": [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://cointelegraph.com/rss",
        "https://decrypt.co/feed"
    ],
    "EUROPE_UK": [
        "https://www.theregister.com/headlines.atom",
        "https://tech.eu/feed/",
        "https://thenextweb.com/feed",
        "https://www.siliconrepublic.com/feed"
    ],
    "ASIA_PACIFIC": [
        "https://www.techinasia.com/feed",
        "https://technode.com/feed/",
        "https://e27.co/feed/",
        "https://restofworld.org/feed/latest"
    ],
    "GLOBAL_RESEARCH": [
        "https://www.sciencedaily.com/rss/computers_math/artificial_intelligence.xml",
        "https://phys.org/rss-feed/technology-news/"
    ]
}

# ============================================================
#  HIGH-IMAGE-QUALITY FEED WHITELIST
#  These sources reliably publish 1200px+ lead images in RSS.
#  Prioritized by scraper.py when ranking visual stories.
# ============================================================
HIGH_IMAGE_QUALITY_SOURCES = [
    "techcrunch.com",
    "theverge.com",
    "engadget.com",
    "arstechnica.com",
    "venturebeat.com",
    "9to5mac.com",
    "9to5google.com",
    "gsmarena.com",
    "tomshardware.com",
    "space.com",
    "spacenews.com",
    "thehackernews.com",
    "bleepingcomputer.com",
    "polygon.com",
    "ign.com",
    "gamespot.com",
    "mashable.com",
    "dailydot.com"
]

# ============================================================
#  SUBREDDIT MAPPING — tech-only, no worldnews/geopolitics
# ============================================================
GENRE_SUBREDDITS = {
    "AI_TECH": ["MachineLearning", "artificial", "ChatGPT", "singularity", "OpenAI"],
    "DEV_SECURITY": ["programming", "netsec", "cybersecurity", "webdev"],
    "SPACE_DEEPTECH": ["space", "astronomy", "QuantumComputing"],
    "GADGETS_HARDWARE": ["gadgets", "hardware", "technology", "Android", "apple"],
    "GAMING_ESPORTS": ["gaming", "Games", "pcgaming", "esports"],
    "INTERNET_CULTURE": ["InternetIsBeautiful", "interestingasfuck", "technology"],
    "BUSINESS_STARTUPS": ["startups", "Entrepreneur"],
    "CRYPTO_WEB3": ["CryptoCurrency", "Bitcoin", "ethereum"],
    "ALL": ["technology", "gadgets", "MachineLearning", "artificial",
            "space", "gaming", "programming"]
}

# ============================================================
#  DEFAULT REDDIT POOL — tech-only
# ============================================================
REDDIT_SUBREDDITS = [
    "technology", "MachineLearning", "artificial", "gadgets",
    "technews", "programming", "webdev", "CyberSecurity",
    "Android", "apple", "pcgaming", "gaming",
    "space", "singularity", "OpenAI"
]

# ============================================================
#  CLASSIFICATION TAXONOMY — MASS-APPEAL TECH ONLY
# ============================================================
CATEGORY_TAXONOMY = {
    "AI & Innovation": [
        "ai", "artificial intelligence", "llm", "gpt", "openai", "deepmind",
        "model", "transformer", "neural", "agent", "robot", "robotics",
        "machine learning", "claude", "gemini", "anthropic", "nvidia", "gpu",
        "chatgpt", "copilot", "midjourney", "stable diffusion", "sora"
    ],
    "Tech & Web Culture": [
        "google", "apple", "microsoft", "meta", "software", "code", "github",
        "developer", "framework", "linux", "cloud", "aws", "open source",
        "algorithm", "app", "platform", "privacy", "security", "hacker",
        "iphone", "android", "windows", "macos", "chrome", "browser",
        "social media", "tiktok", "instagram", "youtube", "x.com", "twitter"
    ],
    "Gadgets & Consumer Hardware": [
        "phone", "smartphone", "laptop", "tablet", "earbuds", "headphones",
        "smartwatch", "wearable", "gpu", "cpu", "chip", "processor",
        "samsung", "oneplus", "xiaomi", "pixel", "macbook", "ipad",
        "review", "launch", "specs", "benchmark", "unboxing"
    ],
    "Space & Deep Tech": [
        "isro", "nasa", "spacex", "space", "moon", "mars", "rocket",
        "satellite", "orbit", "telescope", "quantum", "fusion", "physics",
        "astronomy", "cosmos", "solar", "starship", "artemis", "chandrayaan"
    ],
    "Gaming & Esports": [
        "game", "gaming", "playstation", "xbox", "nintendo", "steam",
        "esports", "valorant", "fortnite", "minecraft", "gta", "console",
        "pc gaming", "twitch", "streamer", "fps", "rpg"
    ],
    "Business & Consumer Tech": [
        "startup", "funding", "invest", "ipo", "acquisition", "merger",
        "valuation", "billion", "million", "revenue", "ceo", "layoff",
        "tech company", "silicon valley", "venture"
    ],
    "Cybersecurity & Threats": [
        "cve", "vulnerability", "malware", "ransomware", "zero-day", "exploit",
        "phishing", "breach", "hack", "hacker", "ddos", "cyberattack", "patch",
        "cisa", "backdoor", "infosec", "threat actor", "spyware"
    ],
    "Cloud & Infrastructure": [
        "cloud", "aws", "azure", "gcp", "kubernetes", "docker", "serverless",
        "devops", "datacenter", "database", "sql", "postgresql", "microservices",
        "networking", "cloudflare", "api", "backend", "linux", "kernel"
    ],
    "CleanTech & Energy": [
        "ev", "battery", "electric vehicle", "solar", "cleantech", "renewable",
        "tesla", "grid", "lithium", "energy storage", "wind power", "emissions"
    ],
    "Crypto & Web3": [
        "crypto", "bitcoin", "ethereum", "blockchain", "web3", "defi",
        "wallet", "token", "solana", "mining", "ledger", "nft"
    ]
}


import hashlib
from urllib.parse import urlparse

def get_deterministic_id(seed_text: str) -> str:
    """Generates an ultra-reliable, cross-process, collision-resistant 16-char ID."""
    if not seed_text:
        return "0000000000000000"
    return hashlib.sha256(seed_text.strip().encode("utf-8")).hexdigest()[:16]


def canonical_publisher_name(url: str, raw_title: str = "") -> str:
    """Normalizes feed domains and titles into clean, authoritative publisher names."""
    domain = urlparse(url).netloc.lower() if url else ""
    raw_lower = (raw_title or "").lower()

    if "techcrunch.com" in domain or "techcrunch" in raw_lower:
        return "TechCrunch"
    if "theverge.com" in domain or "the verge" in raw_lower:
        return "The Verge"
    if "arstechnica.com" in domain or "ars technica" in raw_lower:
        return "Ars Technica"
    if "wired.com" in domain or "wired" in raw_lower:
        return "Wired"
    if "engadget.com" in domain:
        return "Engadget"
    if "venturebeat.com" in domain:
        return "VentureBeat"
    if "bleepingcomputer.com" in domain:
        return "BleepingComputer"
    if "thehackernews.com" in domain:
        return "The Hacker News"
    if "krebsonsecurity.com" in domain:
        return "Krebs on Security"
    if "cisa.gov" in domain:
        return "CISA Alerts"
    if "theregister.com" in domain:
        return "The Register"
    if "tech.eu" in domain:
        return "Tech.eu"
    if "thenextweb.com" in domain:
        return "The Next Web"
    if "techinasia.com" in domain:
        return "Tech in Asia"
    if "technode.com" in domain:
        return "TechNode"
    if "e27.co" in domain:
        return "e27"
    if "restofworld.org" in domain:
        return "Rest of World"
    if "sciencedaily.com" in domain:
        return "ScienceDaily"
    if "phys.org" in domain:
        return "Phys.org"
    if "space.com" in domain:
        return "Space.com"
    if "spacenews.com" in domain:
        return "SpaceNews"
    if "coindesk.com" in domain:
        return "CoinDesk"
    if "cointelegraph.com" in domain:
        return "Cointelegraph"
    if "decrypt.co" in domain:
        return "Decrypt"
    if "mashable.com" in domain:
        return "Mashable"
    if "knowyourmeme.com" in domain:
        return "Know Your Meme"
    if "polygon.com" in domain:
        return "Polygon"
    if "ign.com" in domain:
        return "IGN"
    if "gamespot.com" in domain:
        return "GameSpot"
    if "pcgamer.com" in domain:
        return "PC Gamer"
    if "tomshardware.com" in domain:
        return "Tom's Hardware"
    if "gsmarena.com" in domain:
        return "GSMArena"
    if "electrek.co" in domain:
        return "Electrek"
    if "inc42.com" in domain:
        return "Inc42"
    if "yourstory.com" in domain:
        return "YourStory"
    if "dev.to" in domain:
        return "Dev.to"
    if "github.com" in domain:
        return "GitHub Trending"
    if "arxiv.org" in domain:
        return "arXiv AI Labs"
    if "huggingface.co" in domain:
        return "Hugging Face"
    if "nasa.gov" in domain or "nasa" in raw_lower:
        return "NASA"

    # Fallback to cleaning raw title
    clean = re.sub(r'( - Latest| RSS Feed| Newsfeed| News| Headlines|: Bitcoin.*).*', '', raw_title, flags=re.IGNORECASE).strip()
    return clean if clean else (domain if domain else "Verified Source")
