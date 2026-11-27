import os
import re
import html
import requests
import feedparser
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any
from config import DOWNLOAD_DIR, get_deterministic_id
from procedural_visual import generate_procedural_backdrop

REALISTIC_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://google.com"
}


NOISE_KEYWORDS = (
    "black friday",
    "cyber monday",
    "record-low price",
    "best price",
    "gift guide",
    "buying guide",
    "coupon code",
    "promo code",
    "walmart",
    "best buy",
    "amazon deals",
)
_NOISE_REGEX = re.compile(r"\b(save \$\d+|\d+% off|deals? of the day|on sale for \$\d+)\b", re.IGNORECASE)


def is_consumer_noise(title: str, summary: str = "") -> bool:
    """Returns True for retail deals, shopping promos, and consumer lifestyle fluff."""
    hay = f"{title or ''} {summary or ''}".lower()
    if any(k in hay for k in NOISE_KEYWORDS):
        return True
    if _NOISE_REGEX.search(hay):
        return True
    return False


def finalize_complete_summary(text: str, title: str = "", max_words: int = 45) -> str:
    """Ensures summaries end on complete sentences without trailing '...' cutoffs."""
    if not text or not isinstance(text, str):
        return ""
    cleaned = html.unescape(html.unescape(text)).strip()
    cleaned = re.sub(r"(\[\s*\.{3}\s*\]|\.{3,}|…)+\s*$", "", cleaned).strip()
    cleaned = re.sub(r"\b(read more|continue reading)\b.*$", "", cleaned, flags=re.IGNORECASE).strip()
    if not cleaned:
        return (title.strip().rstrip(".") + ".") if title else ""

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    complete = [s for s in sentences if s[-1] in ".!?"]
    if complete:
        kept: List[str] = []
        wc = 0
        for s in complete:
            words = s.split()
            if wc + len(words) <= max_words or not kept:
                kept.append(s)
                wc += len(words)
            else:
                break
        return " ".join(kept).strip()

    words = cleaned.split()
    if len(words) < 6 and title:
        return title.strip().rstrip(".") + "."
    if len(words) > max_words:
        words = words[:max_words]
    out = " ".join(words).rstrip(",;:-")
    if out and out[-1] not in ".!?":
        out += "."
    return out


def clean_summary_text(raw_html: str, max_words: int = 45) -> str:
    if not raw_html or not isinstance(raw_html, str):
        return ""
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "a", "form", "iframe", "noscript"]):
        tag.decompose()
    text = " ".join(soup.get_text(separator=" ").split())

    # Strip marketing & sponsor noise
    text = re.sub(r"presented by [^.\n]+", "", text, flags=re.IGNORECASE)
    text = re.sub(r"sponsored by [^.\n]+", "", text, flags=re.IGNORECASE)
    return finalize_complete_summary(text, max_words=max_words)


def fetch_hn_item(item_id: int) -> Dict[str, Any]:
    try:
        url = f"https://hacker-news.firebaseio.com/v0/item/{item_id}.json"
        res = requests.get(url, headers=REALISTIC_HEADERS, timeout=4)
        if res.status_code == 200:
            item = res.json()
            if item and item.get("type") == "story" and item.get("title"):
                score = item.get("score", 0)
                comments = item.get("descendants", 0)
                title = item.get("title", "").strip()
                uid = f"hn_{item_id}"
                # Generate clean procedural visual for HN launches
                local_img = generate_procedural_backdrop("Dev & Cloud Infrastructure", title, uid)

                return {
                    "id": uid,
                    "title": title,
                    "summary": f"Discussion on Hacker News with {score} points and {comments} comments.",
                    "link": item.get("url") or f"https://news.ycombinator.com/item?id={item_id}",
                    "source": "Hacker News",
                    "category": "Tech & Web Culture",
                    "score": min(100, 50 + (score // 10)),
                    "image_url": None,
                    "image_path": local_img,
                    "published_at": item.get("time")
                }
    except Exception:
        pass
    return None


def fetch_hacker_news(limit: int = 15) -> List[Dict[str, Any]]:
    """Pulls top trending technical stories and Show HN launches."""
    stories = []
    try:
        top_url = "https://hacker-news.firebaseio.com/v0/topstories.json"
        res = requests.get(top_url, headers=REALISTIC_HEADERS, timeout=4)
        if res.status_code == 200:
            top_ids = res.json()[:limit]
            with ThreadPoolExecutor(max_workers=10) as executor:
                results = executor.map(fetch_hn_item, top_ids)
                stories = [r for r in results if r]
    except Exception as e:
        print(f"[-] Hacker News fetch error: {e}")
    return stories


def fetch_huggingface_papers(limit: int = 10) -> List[Dict[str, Any]]:
    """Fetches high-impact AI research papers upvoted by the ML community."""
    papers = []
    try:
        url = "https://huggingface.co/api/daily_papers"
        res = requests.get(url, headers=REALISTIC_HEADERS, timeout=5)
        if res.status_code == 200:
            data = res.json()
            for entry in data[:limit]:
                paper = entry.get("paper", {})
                title = html.unescape(paper.get("title", "").strip())
                summary_raw = paper.get("summary", "")
                pid = str(paper.get("id") or get_deterministic_id(title))
                upvotes = entry.get("numUpvotes", paper.get("upvotes", 0))

                # Procedural visual for AI paper
                local_img = generate_procedural_backdrop("AI & Innovation", title, f"hf_{pid}")

                papers.append({
                    "id": f"hf_{pid}",
                    "title": f"AI Paper: {title}",
                    "summary": html.unescape(clean_summary_text(summary_raw, max_words=32)),
                    "link": f"https://huggingface.co/papers/{pid}",
                    "source": "Hugging Face Research",
                    "category": "AI & Innovation",
                    "score": min(100, 65 + upvotes * 3),
                    "image_url": paper.get("mediaUrl") or None,
                    "image_path": local_img,
                    "why_it_matters": "Peer-vetted research shaping upcoming generation of AI systems."
                })
    except Exception as e:
        print(f"[-] Hugging Face papers fetch error: {e}")
    return papers


def fetch_arxiv_ai(limit: int = 8) -> List[Dict[str, Any]]:
    """Fetches the latest preprints from arXiv Computer Science & AI."""
    breakthroughs = []
    try:
        feed = feedparser.parse("https://rss.arxiv.org/rss/cs.AI")
        for entry in feed.entries[:limit]:
            raw_title = entry.get("title", "").strip()
            cleaned_title = html.unescape(re.sub(r'^(cs\.[A-Za-z]+:\s*)+', '', raw_title).strip())
            summary = html.unescape(clean_summary_text(entry.get("summary", ""), max_words=30))
            link = entry.get("link", "")
            uid = get_deterministic_id(link or cleaned_title)

            # Procedural visual for arXiv paper
            local_img = generate_procedural_backdrop("AI & Innovation", cleaned_title, f"arxiv_{uid}")

            breakthroughs.append({
                "id": f"arxiv_{uid}",
                "title": f"arXiv: {cleaned_title}",
                "summary": summary,
                "link": link,
                "source": "arXiv AI Labs",
                "category": "AI & Innovation",
                "score": 75,
                "image_url": None,
                "image_path": local_img,
                "why_it_matters": "Fundamental algorithmic research fresh from arXiv preprint labs."
            })
    except Exception as e:
        print(f"[-] arXiv fetch error: {e}")
    return breakthroughs


def collect_all_sources(genre_key: str = "ALL") -> List[Dict[str, Any]]:
    """
    Unified, ultra-resilient master harvester.
    Combines RSS, APIs, NASA, Reddit, Hacker News, Hugging Face, arXiv.
    All stories guaranteed to have verified high-res visual assets (either photo or procedural).
    """
    from scraper import fetch_news_by_genre
    from visual_harvester import get_high_value_visual_stories
    from trend_engine import get_reddit_trending_posts

    all_items = []

    print("[1/5] Ingesting RSS Feeds & Dev APIs (with realistic browser headers)...")
    news_stories = fetch_news_by_genre(genre_key)
    all_items.extend(news_stories)

    print("[2/5] Ingesting Visual Space & DeepTech assets...")
    if genre_key in ["ALL", "AI_TECH", "GADGETS_HARDWARE", "SPACE_DEEPTECH"]:
        visual_stories = get_high_value_visual_stories()
        all_items.extend(visual_stories)

    print("[3/5] Ingesting Reddit Community debates...")
    reddit_stories = get_reddit_trending_posts(genre_key)
    all_items.extend(reddit_stories)

    print("[4/5] Ingesting Hacker News developer trends...")
    hn_stories = fetch_hacker_news(limit=15)
    all_items.extend(hn_stories)

    print("[5/5] Ingesting Hugging Face & arXiv Research Papers...")
    if genre_key in ["ALL", "AI_TECH", "DEV_SECURITY"]:
        hf_papers = fetch_huggingface_papers(limit=10)
        arxiv_papers = fetch_arxiv_ai(limit=8)
        all_items.extend(hf_papers)
        all_items.extend(arxiv_papers)

    filtered = []
    noise_items = []
    for it in all_items:
        if is_consumer_noise(it.get("title", ""), it.get("summary", "")):
            noise_items.append(it)
        else:
            filtered.append(it)
    try:
        from source_manager import record_source_batch, discover_candidate_domains
        record_source_batch(filtered, noise_items=noise_items)
        discover_candidate_domains(filtered)
    except Exception:
        pass
    print(f"✅ Total Raw Stories Harvested: {len(filtered)} (dropped {len(noise_items)} consumer/deal noise items)")
    return filtered


if __name__ == "__main__":
    import time
    start = time.time()
    items = collect_all_sources("ALL")
    elapsed = time.time() - start
    print(f"\nBenchmark: Ingested {len(items)} stories in {elapsed:.2f} seconds!")
    with_images = sum(1 for i in items if i.get("image_path") and os.path.exists(i["image_path"]))
    print(f"Visual asset coverage: {with_images}/{len(items)} ({with_images/len(items)*100:.1f}%)")
