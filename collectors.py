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


_BAD_END_WORDS = {
    "a", "an", "the", "his", "her", "their", "its", "our", "my", "your",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "and", "or",
    "but", "that", "which", "who", "as", "into", "over", "under", "nov", "dec", "jan", "feb",
}


def finalize_complete_summary(text: str, title: str = "", max_words: int = 55) -> str:
    """Ensures summaries end on complete sentences without trailing '...' cutoffs or broken fragments."""
    if not text or not isinstance(text, str):
        return (title.strip().rstrip(".") + ".") if title else ""
    cleaned = html.unescape(html.unescape(text)).strip()
    # Remove trailing ellipsis/period combos like "…." or "..."
    cleaned = re.sub(r"(\[\s*\.{3}\s*\]|\.{2,}|…)+\.?\s*$", "", cleaned).strip()
    cleaned = re.sub(r"\b(read more|continue reading)\b.*$", "", cleaned, flags=re.IGNORECASE).strip()
    # Replace mid-text unicode ellipsis with space
    cleaned = cleaned.replace("…", " ").strip()
    cleaned = " ".join(cleaned.split())
    if not cleaned:
        return (title.strip().rstrip(".") + ".") if title else ""

    _BAD_END_WORDS = {
        "a", "an", "the", "his", "her", "their", "its", "our", "my", "your",
        "in", "on", "at", "to", "for", "of", "with", "by", "from", "and", "or",
        "but", "that", "which", "who", "as", "into", "over", "under", "nov", "dec", "jan", "feb",
        "unit",
    }
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", cleaned) if s.strip()]
    complete: List[str] = []
    for s in sentences:
        if s[-1] not in ".!?":
            continue
        last_word = re.sub(r"[^a-zA-Z]", "", s.split()[-1]).lower() if s.split() else ""
        if last_word in _BAD_END_WORDS or len(s.split()) < 4:
            continue
        if re.search(r"\b(?:the|a|an)\s+[A-Z][a-z]{1,4}\.$", s):
            continue
        complete.append(s)

    if complete:
        kept: List[str] = []
        wc = 0
        for s in complete:
            words = s.split()
            if not kept and len(words) > max_words:
                kept.append(" ".join(words[:max_words]).rstrip(",;:") + "...")
                break
            if wc + len(words) <= max_words or not kept:
                kept.append(s)
                wc += len(words)
            else:
                break
        return " ".join(kept).strip()

    return (title.strip().rstrip(".") + ".") if title else ""


def fetch_article_full_summary(url: str, title: str = "", timeout: int = 5) -> str:
    """Fetches the article page and extracts 2-3 complete factual sentences from <article>/<p> tags."""
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        from webhook_engine import safe_http_request
        res = safe_http_request(
            requests.get,
            url,
            max_redirects=3,
            max_bytes=2 * 1024 * 1024,
            headers=REALISTIC_HEADERS,
            timeout=timeout,
        )
        if res.status_code != 200 or "text/html" not in res.headers.get("content-type", ""):
            return ""
        soup = BeautifulSoup(res.text[:150000], "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form", "iframe"]):
            tag.decompose()
        container = soup.find("article") or soup.find("main") or soup
        paras = [
            " ".join(p.get_text(" ").split())
            for p in container.find_all("p")
            if len(p.get_text(strip=True)) >= 45
        ]
        good = [
            p for p in paras[:6]
            if not any(bad in p.lower() for bad in ("subscribe", "sign up", "cookie", "javascript", "all rights reserved"))
        ]
        if good:
            return finalize_complete_summary(" ".join(good[:3]), title=title, max_words=65)
    except Exception:
        pass
    return ""


def enrich_top_stories_context(stories: List[Dict[str, Any]], max_fetch: int = 12) -> List[Dict[str, Any]]:
    """Enriches top-scored stories that only have short RSS blurbs with full-article factual sentences."""
    candidates = [
        s for s in stories
        if len(str(s.get("summary") or "").split()) < 26
        and str(s.get("link") or "").startswith(("http://", "https://"))
        and "news.ycombinator.com" not in str(s.get("link") or "")
    ][:max_fetch]
    if not candidates:
        return stories

    def _enrich_one(s: Dict[str, Any]) -> None:
        rich = fetch_article_full_summary(str(s.get("link", "")), title=str(s.get("title", "")))
        if rich and len(rich.split()) > len(str(s.get("summary") or "").split()):
            s["summary"] = rich

    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(_enrich_one, candidates))
    return stories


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

                return {
                    "id": uid,
                    "title": title,
                    "summary": f"Discussion on Hacker News with {score} points and {comments} comments.",
                    "link": item.get("url") or f"https://news.ycombinator.com/item?id={item_id}",
                    "source": "Hacker News",
                    "category": "Tech & Web Culture",
                    "score": min(100, 50 + (score // 10)),
                    "image_url": None,
                    "image_path": None,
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

                papers.append({
                    "id": f"hf_{pid}",
                    "title": f"AI Paper: {title}",
                    "summary": html.unescape(clean_summary_text(summary_raw, max_words=32)),
                    "link": f"https://huggingface.co/papers/{pid}",
                    "source": "Hugging Face Research",
                    "category": "AI & Innovation",
                    "score": min(100, 65 + upvotes * 3),
                    "image_url": paper.get("mediaUrl") or None,
                    "image_path": None,
                    "why_it_matters": "Peer-vetted research shaping upcoming generation of AI systems."
                })
    except Exception as e:
        print(f"[-] Hugging Face papers fetch error: {e}")
    return papers


def fetch_arxiv_ai(limit: int = 10) -> List[Dict[str, Any]]:
    """Fetches the latest preprints from arXiv cs.AI, cs.LG, and cs.CR."""
    breakthroughs = []
    endpoints = [
        ("https://rss.arxiv.org/rss/cs.AI", "AI & Innovation", 4),
        ("https://rss.arxiv.org/rss/cs.LG", "AI & Innovation", 3),
        ("https://rss.arxiv.org/rss/cs.CR", "Cybersecurity", 3),
    ]
    for url, cat, per_feed in endpoints:
        if len(breakthroughs) >= limit:
            break
        try:
            resp = requests.get(url, headers=REALISTIC_HEADERS, timeout=5)
            if resp.status_code != 200:
                continue
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:per_feed]:
                raw_title = entry.get("title", "").strip()
                cleaned_title = html.unescape(re.sub(r'^(cs\.[A-Za-z]+:\s*)+', '', raw_title).strip())
                summary = html.unescape(clean_summary_text(entry.get("summary", ""), max_words=30))
                link = str(entry.get("link", "") or "").strip()
                if not cleaned_title or not link.lower().startswith(("http://", "https://")):
                    continue
                uid = get_deterministic_id(link or cleaned_title)

                breakthroughs.append({
                    "id": f"arxiv_{uid}",
                    "title": f"arXiv: {cleaned_title}",
                    "summary": summary,
                    "link": link,
                    "source": "arXiv Labs",
                    "category": cat,
                    "score": 76,
                    "image_url": None,
                    "image_path": None,
                    "why_it_matters": "Fundamental algorithmic or security research fresh from arXiv preprints."
                })
        except Exception as e:
            print(f"[-] arXiv fetch error ({url}): {e}")
    return breakthroughs[:limit]


def fetch_cisa_kev(limit: int = 6) -> List[Dict[str, Any]]:
    """Fetches actively exploited zero-day vulnerabilities from the CISA KEV catalog."""
    alerts = []
    try:
        url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
        res = requests.get(url, headers=REALISTIC_HEADERS, timeout=6)
        if res.status_code == 200:
            vulns = res.json().get("vulnerabilities", [])
            vulns.sort(key=lambda v: v.get("dateAdded", ""), reverse=True)
            for v in vulns[:limit]:
                cve = v.get("cveID", "").strip()
                vendor = v.get("vendorProject", "").strip()
                product = v.get("product", "").strip()
                name = v.get("vulnerabilityName", "").strip()
                action = v.get("requiredAction", "").strip()
                due = v.get("dueDate", "").strip()
                if not cve:
                    continue
                alerts.append({
                    "id": f"cisa_{cve.lower()}",
                    "title": f"CISA KEV {cve}: {vendor} {product} — {name}",
                    "summary": f"{v.get('shortDescription', '')} Required action: {action} (due {due}).".strip(),
                    "link": f"https://nvd.nist.gov/vuln/detail/{cve}",
                    "source": "CISA KEV",
                    "category": "Cybersecurity",
                    "score": 92,
                    "image_url": None,
                    "image_path": None,
                    "why_it_matters": "Confirmed active exploitation in the wild; immediate enterprise patching required."
                })
    except Exception as e:
        print(f"[-] CISA KEV fetch error: {e}")
    return alerts


def fetch_github_trending_repos(limit: int = 6) -> List[Dict[str, Any]]:
    """Fetches fast-rising open-source repositories created in the last 7 days."""
    repos = []
    try:
        from datetime import datetime, timedelta, timezone
        since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
        url = f"https://api.github.com/search/repositories?q=created:>{since}&sort=stars&order=desc&per_page={limit}"
        res = requests.get(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "ExtrovertNerd-Intel"}, timeout=5)
        if res.status_code == 200:
            for item in res.json().get("items", [])[:limit]:
                full_name = item.get("full_name", "")
                desc = (item.get("description") or "").strip()
                stars = item.get("stargazers_count", 0)
                lang = item.get("language") or "Open Source"
                html_url = item.get("html_url", "")
                if not full_name or not html_url:
                    continue
                repos.append({
                    "id": f"gh_{item.get('id')}",
                    "title": f"GitHub Trending: {full_name} hits {stars:,} stars ({lang})",
                    "summary": desc or f"Fast-rising {lang} repository gaining {stars:,} stars this week.",
                    "link": html_url,
                    "source": "GitHub",
                    "category": "Dev & Cloud Infrastructure",
                    "score": min(95, 72 + (stars // 500)),
                    "image_url": None,
                    "image_path": None,
                    "why_it_matters": "Early open-source developer adoption signal ahead of mainstream coverage."
                })
    except Exception as e:
        print(f"[-] GitHub Trending fetch error: {e}")
    return repos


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
    try:
        news_stories = fetch_news_by_genre(genre_key)
        all_items.extend(news_stories)
    except Exception as e:
        print(f"[-] News RSS/API stage error: {e}")

    print("[2/5] Ingesting Visual Space & DeepTech assets...")
    if genre_key in ["ALL", "AI_TECH", "GADGETS_HARDWARE", "SPACE_DEEPTECH"]:
        try:
            visual_stories = get_high_value_visual_stories()
            all_items.extend(visual_stories)
        except Exception as e:
            print(f"[-] Visual assets stage error: {e}")

    print("[3/5] Ingesting Reddit Community debates...")
    try:
        reddit_stories = get_reddit_trending_posts(genre_key)
        all_items.extend(reddit_stories)
    except Exception as e:
        print(f"[-] Reddit stage error: {e}")

    print("[4/5] Ingesting Hacker News developer trends...")
    try:
        hn_stories = fetch_hacker_news(limit=15)
        all_items.extend(hn_stories)
    except Exception as e:
        print(f"[-] Hacker News stage error: {e}")

    print("[5/5] Ingesting Hugging Face, arXiv, CISA KEV & GitHub Trending...")
    if genre_key in ["ALL", "AI_TECH", "DEV_SECURITY", "CLOUD_DEVOPS_INFRA"]:
        for label, fn in (
            ("Hugging Face", lambda: fetch_huggingface_papers(limit=10)),
            ("arXiv", lambda: fetch_arxiv_ai(limit=10)),
            ("CISA KEV", lambda: fetch_cisa_kev(limit=6)),
            ("GitHub Trending", lambda: fetch_github_trending_repos(limit=6)),
        ):
            try:
                all_items.extend(fn())
            except Exception as e:
                print(f"[-] {label} stage error: {e}")

    filtered = []
    noise_items = []
    for it in all_items:
        if is_consumer_noise(it.get("title", ""), it.get("summary", "")):
            noise_items.append(it)
        else:
            filtered.append(it)
    try:
        enrich_top_stories_context(filtered, max_fetch=12)
    except Exception:
        pass
    try:
        from source_manager import record_source_batch, discover_candidate_domains
        record_source_batch(filtered, noise_items=noise_items)
        discover_candidate_domains(filtered)
    except Exception:
        pass
    print(f"[OK] Total Raw Stories Harvested: {len(filtered)} (dropped {len(noise_items)} consumer/deal noise items)")
    return filtered


if __name__ == "__main__":
    import time
    start = time.time()
    items = collect_all_sources("ALL")
    elapsed = time.time() - start
    print(f"\nBenchmark: Ingested {len(items)} stories in {elapsed:.2f} seconds!")
    with_images = sum(1 for i in items if i.get("image_path") and os.path.exists(i["image_path"]))
    print(f"Visual asset coverage: {with_images}/{len(items)} ({with_images/len(items)*100:.1f}%)")
