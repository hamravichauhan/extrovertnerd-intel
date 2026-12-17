import os
import re
import html
import requests
import feedparser
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor
from config import GENRE_FEEDS, DOWNLOAD_DIR, get_deterministic_id, canonical_publisher_name
from procedural_visual import generate_procedural_backdrop

# Modern Realistic Browser Headers to prevent 403 Forbidden blocks
REALISTIC_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://google.com"
}


def clean_summary_text(raw_html: str, max_words: int = 35) -> str:
    """
    Cleans raw HTML, removes tracking pixels, strips ad/sponsor boilerplate,
    and extracts 1-2 complete factual takeaway sentences.
    """
    if not raw_html or not isinstance(raw_html, str):
        return ""

    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "a", "form", "iframe", "noscript"]):
        tag.decompose()

    text = soup.get_text(separator=" ").strip()
    text = " ".join(text.split())

    # Strip marketing & sponsor noise
    ad_patterns = [
        r"presented by [^.\n]+",
        r"sponsored by [^.\n]+",
        r"appeared first on [^.\n]+",
        r"the post [^.\n]+ appeared first on [^.\n]+",
        r"sign up for [^.\n]+ newsletter",
        r"read the full article at [^.\n]+",
        r"click here to read [^.\n]+"
    ]
    for pat in ad_patterns:
        text = re.sub(pat, "", text, flags=re.IGNORECASE)

    sentences = re.split(r'(?<=[.!?])\s+', text)
    extracted = []
    word_count = 0

    for s in sentences:
        s_clean = s.strip()
        if not s_clean or len(s_clean) < 15:
            continue
        # Skip sentences that still carry read more artifacts
        if any(bad in s_clean.lower() for bad in ["read more", "continue reading", "photo by"]):
            continue
        words = s_clean.split()
        if word_count + len(words) <= max_words or not extracted:
            extracted.append(s_clean)
            word_count += len(words)
        else:
            break

    from collectors import finalize_complete_summary
    brief = finalize_complete_summary(" ".join(extracted).strip() or text, max_words=max_words)
    return brief


def extract_best_image_url(entry) -> str:
    """Extracts high-resolution images from RSS metadata or summary HTML."""
    if "media_content" in entry and len(entry.media_content) > 0:
        url = entry.media_content[0].get("url")
        if url and not url.lower().endswith(".gif"):
            return url

    if "media_thumbnail" in entry and len(entry.media_thumbnail) > 0:
        url = entry.media_thumbnail[0].get("url")
        if url and not url.lower().endswith(".gif"):
            return url

    if "links" in entry:
        for link in entry.links:
            if link.get("type", "").startswith("image/") or link.get("rel") == "enclosure":
                href = link.get("href")
                if href and not href.lower().endswith(".gif"):
                    return href

    summary_html = entry.get("summary", "") or entry.get("description", "")
    if "content" in entry and len(entry.content) > 0:
        summary_html += " " + entry.content[0].get("value", "")

    if summary_html:
        soup = BeautifulSoup(summary_html, "html.parser")
        img = soup.find("img")
        if img and img.get("src"):
            src = img.get("src")
            if not src.lower().endswith((".gif", ".svg")) and "1x1" not in src:
                return src

    return None


def download_media_file(image_url: str, unique_id: str) -> str:
    """Downloads image with strict timeout, SSRF guard, and sanitized local filename."""
    if not image_url or not isinstance(image_url, str):
        return None
    safe_uid = re.sub(r"[^a-zA-Z0-9_-]", "", str(unique_id or ""))[:48] or "media"
    try:
        from webhook_engine import safe_http_request
        res = safe_http_request(
            requests.get,
            image_url,
            max_redirects=3,
            max_bytes=6 * 1024 * 1024,
            headers=REALISTIC_HEADERS,
            timeout=4,
        )
        if res.status_code == 200 and len(res.content) > 3000:
            os.makedirs(DOWNLOAD_DIR, exist_ok=True)
            local_path = os.path.join(DOWNLOAD_DIR, f"feed_{safe_uid}.jpg")
            with open(local_path, "wb") as f:
                f.write(res.content)
            return local_path
    except Exception:
        pass
    return None


def fetch_single_feed(url: str):
    """Parses a single RSS feed endpoint with hard 4s circuit breaker."""
    results = []
    try:
        from webhook_engine import safe_http_request
        resp = safe_http_request(
            requests.get,
            url,
            max_redirects=3,
            max_bytes=4 * 1024 * 1024,
            headers=REALISTIC_HEADERS,
            timeout=4,
        )
        if resp.status_code == 200:
            feed = feedparser.parse(resp.content)
            source_raw = feed.feed.get("title", "Global Media")
            source_name = canonical_publisher_name(url, source_raw)

            for entry in feed.entries[:8]:
                raw_title = entry.get("title", "").strip()
                title = html.unescape(raw_title)
                link = str(entry.get("link", "") or "").strip()
                summary_raw = entry.get("summary", "") or entry.get("description", "")
                summary = html.unescape(clean_summary_text(summary_raw))

                if not title or len(title) < 15 or not link.lower().startswith(("http://", "https://")):
                    continue

                raw_img = extract_best_image_url(entry)
                uid = get_deterministic_id(link or title)

                results.append({
                    "id": f"rss_{uid}",
                    "title": title,
                    "summary": summary,
                    "link": link,
                    "source": source_name if source_name else "Verified Source",
                    "image_url": raw_img,
                    "image_path": None,
                    "score": 90
                })
    except Exception:
        pass
    return results


def fetch_api_sources(genre_key: str):
    """Fetches real-time structured API endpoints for Dev/Tech/Startups."""
    api_stories = []

    if genre_key in ["DEV_SECURITY", "AI_TECH", "ALL"]:
        # Dev.to Top Articles
        try:
            res = requests.get("https://dev.to/api/articles?top=1", headers=REALISTIC_HEADERS, timeout=4)
            if res.status_code == 200:
                for item in res.json()[:4]:
                    uid = str(item.get("id"))
                    title = item.get("title", "").strip()
                    item_link = str(item.get("url", "") or "").strip()
                    if not title or not item_link.lower().startswith(("http://", "https://")):
                        continue
                    img_url = item.get("cover_image")

                    api_stories.append({
                        "id": f"devto_{uid}",
                        "title": title,
                        "summary": clean_summary_text(item.get("description", "")),
                        "link": item_link,
                        "source": "Dev.to",
                        "image_url": img_url,
                        "image_path": None,
                        "score": 95
                    })
        except Exception:
            pass

        # Lobste.rs Trending
        try:
            res = requests.get("https://lobste.rs/hottest.json", headers=REALISTIC_HEADERS, timeout=4)
            if res.status_code == 200:
                for item in res.json()[:3]:
                    title = item.get("title", "").strip()
                    uid = str(item.get("short_id"))
                    lob_link = str(item.get("url") or item.get("comments_url") or "").strip()
                    if not title or not lob_link.lower().startswith(("http://", "https://")):
                        continue
                    api_stories.append({
                        "id": f"lobsters_{uid}",
                        "title": title,
                        "summary": clean_summary_text(item.get("description", "")),
                        "link": lob_link,
                        "source": "Lobste.rs",
                        "image_url": None,
                        "image_path": None,
                        "score": 85
                    })
        except Exception:
            pass

    return api_stories


def fetch_news_by_genre(genre_key="ALL"):
    """Fetches target category feeds in parallel using ThreadPoolExecutor."""
    target_urls = GENRE_FEEDS.get(genre_key, [])
    if not target_urls or genre_key == "ALL":
        target_urls = []
        for feeds in GENRE_FEEDS.values():
            target_urls.extend(feeds[:4])

    all_stories = []
    # 6 workers to stay well within cloud 512MB RAM limits
    with ThreadPoolExecutor(max_workers=6) as executor:
        feed_results = executor.map(fetch_single_feed, target_urls)
        for res in feed_results:
            all_stories.extend(res)

    api_stories = fetch_api_sources(genre_key)
    all_stories.extend(api_stories)
    return all_stories
