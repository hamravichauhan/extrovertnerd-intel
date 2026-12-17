import os
import re
import html
import requests
from bs4 import BeautifulSoup
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Any, Optional
from config import DOWNLOAD_DIR, get_deterministic_id
from scraper import REALISTIC_HEADERS, download_media_file


def extract_quantitative_metrics(title: str, summary: str) -> List[str]:
    """
    Extracts hard numbers, valuations, model parameters, CVEs, percentages,
    and performance metrics from headline and summary text.
    """
    combined = f"{title} {summary}"
    metrics = []

    # 1. Currency, Funding & Valuations ($20M, $1.2B, €720, £50M)
    money = re.findall(r'[\$€£]\d+(?:\.\d+)?\s*(?:billion|million|trillion|B|M|k|K)?\b', combined, flags=re.IGNORECASE)
    metrics.extend([m.strip() for m in money if len(m.strip()) > 1])

    # 2. Percentages & Multipliers (+40%, 99.9% fidelity, 10x)
    percentages = re.findall(r'[+-]?\d+(?:\.\d+)?%\s*(?:increase|decrease|efficiency|faster|growth|reduction|fidelity|accuracy)?', combined, flags=re.IGNORECASE)
    metrics.extend([p.strip() for p in percentages if len(p.strip()) > 1])

    multipliers = re.findall(r'\b\d+(?:\.\d+)?x\s*(?:faster|speedup|acceleration|throughput|larger)?\b', combined, flags=re.IGNORECASE)
    metrics.extend([m.strip() for m in multipliers])

    # 3. Model Parameters & Context Windows (67B parameters, 128k context)
    specs = re.findall(r'\b\d+(?:\.\d+)?(?:B|M|T)\s*(?:parameters?|params?|tokens?|context|weights?)\b', combined, flags=re.IGNORECASE)
    metrics.extend([s.strip() for s in specs])

    nanometers = re.findall(r'\b\d+(?:nm|nanometer)\b', combined, flags=re.IGNORECASE)
    metrics.extend([n.strip() for n in nanometers])

    # 4. Cybersecurity CVE IDs & CVSS scores (CVE-2026-1049, CVSS 9.8)
    cve_ids = re.findall(r'\bCVE-\d{4}-\d{4,7}\b', combined, flags=re.IGNORECASE)
    metrics.extend([c.upper().strip() for c in cve_ids])

    cvss_scores = re.findall(r'\bCVSS\s*(?:score\s*)?:?\s*\d+(?:\.\d+)?\b', combined, flags=re.IGNORECASE)
    metrics.extend([cv.strip() for cv in cvss_scores])

    # 5. Scale & Reach Stats (7.3 million visits, 57 illegal services)
    scales = re.findall(r'\b\d+(?:\.\d+)?\s*(?:million|billion|thousand)\s*(?:users|visits|downloads|accounts|devices|queries)\b', combined, flags=re.IGNORECASE)
    metrics.extend([sc.strip() for sc in scales])

    # Deduplicate while preserving order
    seen = set()
    deduped = []
    for m in metrics:
        norm = m.lower().strip()
        if norm not in seen and len(norm) > 1:
            seen.add(norm)
            deduped.append(m)

    return deduped[:5]


def extract_executive_quotes(text: str) -> List[str]:
    """
    Extracts authentic direct quotes enclosed in smart or standard quotation marks.
    Filters out short fragments, code snippets, or single words.
    """
    if not text or not isinstance(text, str):
        return []

    # Matches “...” or "..." or ‘...’
    raw_quotes = re.findall(r'[\"“]([^\"”\n]{12,160})[\"”]', text)
    if not raw_quotes:
        raw_quotes = re.findall(r"[\'‘]([^\'’\n]{15,160})[\'’]", text)

    clean_quotes = []
    for q in raw_quotes:
        q_clean = q.strip()
        # Ensure it looks like a natural spoken sentence or clause
        if len(q_clean.split()) >= 3 and not any(bad in q_clean for bad in ["http", "<", ">", "{", "}", "\\"]):
            clean_quotes.append(q_clean)

    return clean_quotes[:3]


def normalize_clickbait_headline(title: str, summary: str = "") -> str:
    """
    Converts question-mark clickbait, sensationalist teasers, and media tags
    into clean, authoritative declarative statements.
    """
    if not title or not isinstance(title, str):
        return ""

    t = html.unescape(title).strip()

    # 1. Strip media tags like [Images], [Photos], [Video], [Exclusive], - Report
    t = re.sub(r'\s*\[(?:Images|Photos|Video|Exclusive|Watch)\]\s*', '', t, flags=re.IGNORECASE).strip()
    t = re.sub(r'\s*-\s*Report\s*$', '', t, flags=re.IGNORECASE).strip()
    t = re.sub(r'\s*—\s*Report\s*$', '', t, flags=re.IGNORECASE).strip()

    # 2. Strip curiosity-gap openers
    t = re.sub(r"^(?:Here's why|Here is why|Here's|Here is|You won't believe|This is why|The real reason why|The real reason)\s+", "", t, flags=re.IGNORECASE)
    t = re.sub(r"^(?:Everything you need to know about)\s+", "Deep Dive: ", t, flags=re.IGNORECASE)

    # 3. Handle question-mark clickbait if present
    # e.g. "Hyundai IONIQ 3 spotted on US roads: Is the affordable EV coming to the US?"
    if "?" in t:
        parts = t.split(":")
        if len(parts) == 2 and "?" in parts[1]:
            # Keep the informative first half
            t = parts[0].strip()
        elif t.endswith("?"):
            # Strip trailing question mark
            t = t.rstrip("?").strip()

    # Capitalize first letter cleanly
    if t and t[0].islower():
        t = t[0].upper() + t[1:]

    return t.strip()


def fetch_og_article_metadata(url: str, timeout: int = 3) -> Dict[str, Optional[str]]:
    """
    Fast, circuit-broken OpenGraph metadata resolver.
    Fetches the editor-crafted 1200px master hero image and complete lead summary.
    """
    result = {"og_description": None, "og_image": None}
    if not url or not url.startswith("http"):
        return result

    # Skip known blocking or non-article domains
    skip_domains = ["reddit.com", "hacker-news.firebaseio.com", "arxiv.org", "github.com"]
    if any(d in url.lower() for d in skip_domains):
        return result

    try:
        from webhook_engine import safe_http_request
        resp = safe_http_request(
            requests.get,
            url,
            max_redirects=3,
            max_bytes=2 * 1024 * 1024,
            headers=REALISTIC_HEADERS,
            timeout=timeout,
        )
        if resp.status_code == 200 and len(resp.content) > 1000:
            soup = BeautifulSoup(resp.content, "html.parser")

            # 1. Lead Description
            og_desc = soup.find("meta", property="og:description") or \
                      soup.find("meta", attrs={"name": "twitter:description"}) or \
                      soup.find("meta", attrs={"name": "description"})
            if og_desc and og_desc.get("content"):
                desc = html.unescape(og_desc["content"]).strip()
                if len(desc) >= 20 and not desc.lower().startswith("sign up"):
                    result["og_description"] = desc

            # 2. Lead Image (1200px Master Asset)
            og_img = soup.find("meta", property="og:image:secure_url") or \
                     soup.find("meta", property="og:image") or \
                     soup.find("meta", attrs={"name": "twitter:image"})
            if og_img and og_img.get("content"):
                img_url = og_img["content"].strip()
                if img_url.startswith("http") and not img_url.lower().endswith((".svg", ".gif")):
                    result["og_image"] = img_url

    except Exception:
        pass

    return result


def refine_single_story(story: Dict[str, Any], fetch_remote: bool = False, ensure_visual: bool = False) -> Dict[str, Any]:
    """
    Applies the full 5-pillar refinement to an individual story.
    """
    title_raw = story.get("title", "")
    summary_raw = story.get("summary", "")

    # Pillar 5: Clickbait normalization
    clean_title = normalize_clickbait_headline(title_raw, summary_raw)
    story["title"] = clean_title

    # Pillar 1 & 2: Remote OpenGraph lead & image upgrade if truncated or lacking image
    link = story.get("link", "")
    is_truncated = summary_raw.endswith("...") or len(summary_raw) < 25
    has_procedural_only = not story.get("image_path") or "procedural_" in str(story.get("image_path"))

    if fetch_remote and link and (is_truncated or has_procedural_only):
        og_data = fetch_og_article_metadata(link, timeout=3)
        if og_data.get("og_description") and is_truncated:
            from collectors import finalize_complete_summary
            story["summary"] = finalize_complete_summary(og_data["og_description"], title=clean_title, max_words=55)
            summary_raw = story["summary"]

        if og_data.get("og_image") and has_procedural_only:
            story["image_url"] = og_data["og_image"]
            if ensure_visual:
                uid = get_deterministic_id(link or clean_title)
                local_path = download_media_file(og_data["og_image"], uid)
                if local_path and os.path.exists(local_path):
                    story["image_path"] = local_path

    # Pillar 3: Quantitative Metrics & Hard Numbers
    story["metrics"] = extract_quantitative_metrics(story.get("title", ""), story.get("summary", ""))

    # Pillar 4: Executive Direct Quotes
    story["key_quotes"] = extract_executive_quotes(f"{story.get('title', '')} {story.get('summary', '')}")

    # Pillar 2 Visual Guarantee: Generated lazily on demand during dispatch/rendering to stay under 512MB cloud RAM
    if ensure_visual:
        from procedural_visual import ensure_story_visual
        ensure_story_visual(story)

    return story


def batch_refine_high_signal_stories(stories: List[Dict[str, Any]], max_workers: int = 4) -> List[Dict[str, Any]]:
    """
    Concurrent fast refiner for high-signal candidates.
    Applies remote OpenGraph enrichment only to top candidates (virality >= 60 or multi-source).
    Completes in ~1-2 seconds for the entire batch.
    """
    def _worker(s):
        try:
            score = s.get("virality_score", 0)
            source_count = s.get("source_count", 1)
            # Fetch remote metadata only for top stories to preserve high performance
            fetch_remote = (score >= 60 or source_count > 1)
            return refine_single_story(s, fetch_remote=fetch_remote)
        except Exception as ref_err:
            print(f"[-] Story refiner notice: {ref_err}")
            return s

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        refined = list(executor.map(_worker, stories))

    return refined
