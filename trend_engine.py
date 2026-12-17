import os
import re
import html
import requests
import feedparser
from config import TRENDS_RSS_INDIA, DOWNLOAD_DIR, get_deterministic_id

# Safe import for backward compatibility
try:
    from config import GENRE_SUBREDDITS
except ImportError:
    GENRE_SUBREDDITS = {
        "ALL": ["technology", "MachineLearning", "space", "gadgets", "science"]
    }

DEFAULT_TRENDING_KEYWORDS = {
    "tech", "ai", "market", "isro", "space", "launch", "chips", "nvidia",
    "security", "record", "alert", "deepseek", "openai", "google", "apple", "robot"
}


def get_live_search_keywords():
    """Extracts top worldwide trending search queries with multi-region fallback."""
    from datetime import datetime, timezone, timedelta
    keywords = set()

    # 1. Worldwide Most-Read Topics (Live global audience demand)
    try:
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%Y/%m/%d')
        wiki_url = f"https://en.wikipedia.org/api/rest_v1/feed/featured/{yesterday}"
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) ExtrovertNerd/2.0"}
        resp = requests.get(wiki_url, headers=headers, timeout=5)
        if resp.status_code == 200:
            data = resp.json()
            articles = data.get("mostread", {}).get("articles", [])[:15]
            for item in articles:
                title = item.get("titles", {}).get("normalized", "")
                words = [re.sub(r"[^\w]", "", w.lower()) for w in title.split() if len(w) > 3]
                keywords.update(words)
    except Exception as e:
        print(f"[-] Global trends fetch notice: {e}")

    if not keywords:
        return DEFAULT_TRENDING_KEYWORDS
    return keywords.union(DEFAULT_TRENDING_KEYWORDS)


def download_reddit_image(image_url, post_id):
    if not image_url or not any(image_url.lower().endswith(ext) for ext in [".jpg", ".jpeg", ".png", ".webp"]):
        return None
    safe_pid = re.sub(r"[^a-zA-Z0-9_-]", "", str(post_id or ""))[:48] or "post"
    try:
        from webhook_engine import safe_http_request
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
        res = safe_http_request(requests.get, image_url, max_redirects=2, max_bytes=6 * 1024 * 1024, headers=headers, timeout=6)
        if res.status_code == 200 and len(res.content) > 3000:
            os.makedirs(DOWNLOAD_DIR, exist_ok=True)
            local_path = os.path.join(DOWNLOAD_DIR, f"reddit_{safe_pid}.jpg")
            with open(local_path, "wb") as f:
                f.write(res.content)
            return local_path
    except Exception:
        pass
    return None


def get_reddit_trending_posts(genre_key="ALL"):
    """Fetches high-vote discussions matching the target genre."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    }
    reddit_stories = []
    target_subs = GENRE_SUBREDDITS.get(genre_key, GENRE_SUBREDDITS.get("ALL", ["technology"]))

    for sub in target_subs[:3]:
        url = f"https://www.reddit.com/r/{sub}/top.json?t=day&limit=10"
        try:
            res = requests.get(url, headers=headers, timeout=6)
            if res.status_code == 200:
                data = res.json()
                for child in data.get("data", {}).get("children", []):
                    post = child.get("data", {})
                    if post.get("score", 0) > 80:
                        raw_title = post.get("title", "").strip()
                        title = html.unescape(raw_title)
                        permalink = str(post.get("permalink", "") or "").strip()
                        if not title or not permalink.startswith("/"):
                            continue
                        post_id = post.get("id") or get_deterministic_id(permalink or title)
                        img_url = post.get("url", "")
                        local_img = download_reddit_image(img_url, post_id)

                        reddit_stories.append({
                            "id": f"reddit_{post_id}",
                            "title": title,
                            "source": f"r/{sub}",
                            "score": post.get("score", 0),
                            "comments": post.get("num_comments", 0),
                            "link": f"https://reddit.com{permalink}",
                            "image_url": img_url,
                            "image_path": local_img,
                            "category": "Community Discussion"
                        })
        except Exception:
            pass

    return reddit_stories