import os
import re
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional, Tuple
from config import get_deterministic_id
from intelligence import get_token_set, calculate_jaccard_similarity
from vault import find_candidate_historical_stories, save_story_arc, get_story_arc


def format_story_date(iso_str: str) -> str:
    """Converts an ISO timestamp into a clean, human-friendly relative date tag."""
    if not iso_str:
        return "Recent"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        # Strip timezone if present for naive comparison
        dt_naive = dt.replace(tzinfo=None)
        now = datetime.now()
        diff = now - dt_naive

        if diff.total_seconds() < 86400 and dt_naive.day == now.day:
            return "Today"
        elif diff.total_seconds() < 172800 and dt_naive.day == (now - timedelta(days=1)).day:
            return "Yesterday"
        else:
            return dt_naive.strftime("%b %d")
    except Exception:
        return "Recent"


def is_story_part_of_arc(current: Dict[str, Any], past: Dict[str, Any]) -> Tuple[bool, float]:
    """
    Evaluates whether a past story belongs to the same developing narrative arc.
    Requires:
    1. Same primary entity (e.g. Nvidia, Anthropic, OpenAI).
    2. Meaningful topic or shared person overlap.
    3. At least 4 hours apart (to ensure it represents an evolving chapter, not a duplicate crawl).
    """
    curr_id = str(current.get("id", ""))
    past_id = str(past.get("id", ""))
    if curr_id and past_id and curr_id == past_id:
        return False, 0.0

    # Ensure minimum 5-minute spacing to represent evolving reporting, not concurrent crawl
    try:
        t_curr = datetime.fromisoformat(str(current.get("harvested_at", datetime.now().isoformat())).replace("Z", ""))
        t_past = datetime.fromisoformat(str(past.get("harvested_at", datetime.now().isoformat())).replace("Z", ""))
        time_diff_min = abs((t_curr - t_past).total_seconds()) / 60.0
        if time_diff_min < 5.0:
            return False, 0.0
    except Exception:
        pass

    curr_title = current.get("title", "")
    past_title = past.get("title", "")

    tokens_curr = get_token_set(curr_title)
    tokens_past = get_token_set(past_title)
    shared_tokens = tokens_curr.intersection(tokens_past)

    # Reject identical headlines (those are duplicate crawls, not evolving arc chapters)
    token_sim = calculate_jaccard_similarity(tokens_curr, tokens_past)
    if token_sim >= 0.85:
        return False, 0.0

    # 1. Check shared key individuals (e.g. Jensen Huang, Donald Trump, Sam Altman)
    curr_people = set(current.get("key_people") or [])
    past_people = set(past.get("key_people") or [])
    if isinstance(past.get("key_people"), str):
        try:
            past_people = set(json.loads(past["key_people"]))
        except Exception:
            past_people = set()

    shared_people = curr_people.intersection(past_people)

    # Rule 1: Shared key person + at least 1 shared content keyword
    if len(shared_people) > 0 and len(shared_tokens) >= 1:
        return True, 0.85

    # Rule 2: Same primary entity + at least 2 shared content tokens (Jaccard >= 0.18)
    if len(shared_tokens) >= 2 and token_sim >= 0.18:
        return True, 0.75 + (token_sim * 0.25)

    # Rule 3: Semantic similarity for evolving chapters with differently worded headlines
    try:
        from semantic_engine import embed_texts, get_story_text, cosine_similarity
        vecs = embed_texts([get_story_text(current), get_story_text(past)])
        if vecs and len(vecs) == 2:
            sem_sim = cosine_similarity(vecs[0], vecs[1])
            if 0.68 <= sem_sim < 0.94:
                return True, round(0.75 + (sem_sim - 0.68) * 0.8, 3)
    except Exception:
        pass

    return False, 0.0


def build_or_update_story_arc(story: Dict[str, Any], hours_back: int = 168) -> Optional[Dict[str, Any]]:
    """
    Searches the vault for historical chapters of this story.
    If historical predecessors are found, compiles a chronological Story Arc Timeline.
    """
    entity = story.get("primary_entity")
    if not entity or entity in ("Technology Ecosystem", "Software & Systems", "Ecosystem"):
        return None

    # Search for prior stories involving the same entity
    candidates = find_candidate_historical_stories(entity, hours_back=hours_back, limit=40)
    if not candidates:
        return None

    matched_past_chapters = []
    for past in candidates:
        is_match, score = is_story_part_of_arc(story, past)
        if is_match:
            matched_past_chapters.append(past)

    if not matched_past_chapters:
        return None

    # Sort historical chapters chronologically (oldest first)
    matched_past_chapters.sort(key=lambda x: str(x.get("harvested_at", "")))

    # Deduplicate closely phrased historical chapters
    unique_past = []
    seen_titles = set()
    for p in matched_past_chapters:
        clean_t = p.get("title", "").strip().lower()
        if clean_t not in seen_titles:
            seen_titles.add(clean_t)
            unique_past.append(p)

    if not unique_past:
        return None

    # Determine or inherit arc_id
    existing_arc_id = None
    for p in unique_past:
        if p.get("arc_id"):
            existing_arc_id = p["arc_id"]
            break

    if not existing_arc_id:
        seed = f"{entity}_{unique_past[0].get('id', '')}"
        existing_arc_id = f"arc_{get_deterministic_id(seed)}"

    # Construct the chronological timeline
    timeline = []
    for idx, p in enumerate(unique_past, start=1):
        timeline.append({
            "chapter": idx,
            "story_id": p.get("id"),
            "date": format_story_date(p.get("harvested_at")),
            "title": p.get("title"),
            "source": p.get("source", "Verified"),
            "link": p.get("link", ""),
            "summary": (p.get("summary") or "")[:140]
        })

    # Add the current story as the latest chapter
    latest_chapter_num = len(timeline) + 1
    timeline.append({
        "chapter": latest_chapter_num,
        "story_id": story.get("id"),
        "date": "Today (Latest)",
        "title": story.get("title"),
        "source": story.get("covered_by") or story.get("source", "Verified"),
        "link": story.get("link", ""),
        "summary": (story.get("fused_brief") or story.get("summary") or "")[:140]
    })

    first_seen = unique_past[0].get("harvested_at", datetime.now().isoformat())
    last_updated = story.get("harvested_at", datetime.now().isoformat())

    # Generate an elegant executive Arc Title
    people_str = f" ({', '.join(story.get('key_people', []))})" if story.get("key_people") else ""
    arc_title = f"{entity}{people_str}: Developing Narrative ({latest_chapter_num} Chapters)"

    summary_arc = (
        f"Ongoing developing story involving {entity}. "
        f"Tracking {latest_chapter_num} major milestones reported across {unique_past[0].get('source')} and {story.get('covered_by', story.get('source'))}."
    )
    try:
        from ai_analyst import summarize_story_arc_with_ai
        ai_arc_summary = summarize_story_arc_with_ai(existing_arc_id, arc_title, timeline)
        if ai_arc_summary:
            summary_arc = ai_arc_summary[:500]
    except Exception:
        pass

    arc_data = {
        "arc_id": existing_arc_id,
        "arc_title": arc_title,
        "primary_entity": entity,
        "event_type": story.get("event_type", "INDUSTRY_ANALYSIS"),
        "first_seen": first_seen,
        "last_updated": last_updated,
        "chapter_count": latest_chapter_num,
        "summary_arc": summary_arc,
        "timeline": timeline
    }

    # Persist the arc definition in SQLite
    save_story_arc(arc_data)

    return arc_data


def link_chronological_story_arcs(stories: List[Dict[str, Any]], hours_back: int = 168) -> List[Dict[str, Any]]:
    """
    Enriches all high-signal stories with their historical story arcs.
    Injects `arc_id` and `arc_timeline` into each relevant story object.
    """
    arc_count = 0
    for story in stories:
        arc = build_or_update_story_arc(story, hours_back=hours_back)
        if arc:
            story["arc_id"] = arc["arc_id"]
            story["arc_title"] = arc["arc_title"]
            story["arc_chapter"] = arc["chapter_count"]
            story["arc_timeline"] = arc["timeline"]
            arc_count += 1

    return stories
