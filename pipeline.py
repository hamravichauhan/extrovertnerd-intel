import os
import sys
import json
import re
import shutil
import glob
from datetime import datetime, timedelta
from config import DATA_DIR, PAGE_HANDLE, POSTS_DIR, DOWNLOAD_DIR
from collectors import collect_all_sources
from intelligence import cluster_and_enrich_stories, assign_tiers
from timeline import link_chronological_story_arcs
from data_refiner import batch_refine_high_signal_stories
from vault import save_stories_to_vault, get_vault_stats, get_categorized_digest

# Isolated Platform Modules
from platforms.linkedin.deck_generator import build_linkedin_executive_deck
from platforms.instagram.generator import build_instagram_carousel
from platforms.newsletter.generator import build_daily_newsletter
from platforms.twitter.generator import build_twitter_thread
from report_generator import generate_b2b_executive_report
from platforms.telegram_pro.dispatcher import dispatch_high_signal_stories
from platforms.telegram_pro.churn_manager import run_churn_cycle

# ============================================================
#  LOCAL TEST MODE FLAG
#  Set environment variable LOCAL_TEST_MODE=true for local tests.
#  Defaults to False (production behavior: Telegram + Instagram).
# ============================================================
LOCAL_TEST_MODE = os.getenv("LOCAL_TEST_MODE", "false").lower() in ("true", "1")

HISTORY_FILE = os.path.join(DATA_DIR, "posted_history.json")
EXPORTS_DIR = os.path.join(DATA_DIR, "exports")

# Isolated Platform Output Directories
DIR_LINKEDIN = os.path.join(EXPORTS_DIR, "linkedin")
DIR_INSTAGRAM = os.path.join(EXPORTS_DIR, "instagram")
DIR_NEWSLETTER = os.path.join(EXPORTS_DIR, "newsletter")
DIR_TWITTER = os.path.join(EXPORTS_DIR, "twitter")

for d in [EXPORTS_DIR, DIR_LINKEDIN, DIR_INSTAGRAM, DIR_NEWSLETTER, DIR_TWITTER]:
    os.makedirs(d, exist_ok=True)


def load_posted_history():
    if not os.path.exists(HISTORY_FILE):
        return []
    try:
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return list(data.values())
            elif isinstance(data, list):
                return data
            return []
    except Exception:
        return []


def save_posted_history(history_data):
    os.makedirs(DATA_DIR, exist_ok=True)
    cutoff = (datetime.now() - timedelta(hours=48)).isoformat()
    cleaned = []
    for item in history_data:
        if isinstance(item, dict):
            if item.get("timestamp", "") > cutoff:
                cleaned.append(item)
        elif isinstance(item, str):
            cleaned.append({"title": item, "timestamp": datetime.now().isoformat()})

    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2)


def get_selected_genre():
    if "--genre" in sys.argv:
        try:
            idx = sys.argv.index("--genre") + 1
            return sys.argv[idx].strip().upper()
        except IndexError:
            pass
    return "ALL"


def purge_local_storage(carousel_folder):
    """Clears temporary media cache while preserving permanent database & isolated exports."""
    print("[*] Cleaning up temporary storage...")
    if os.path.exists(carousel_folder):
        try:
            shutil.rmtree(carousel_folder)
            print(f"    🗑️ Cleaned temporary post render folder: {os.path.basename(carousel_folder)}")
        except Exception as e:
            print(f"    [-] Notice deleting carousel folder: {e}")

    if os.path.exists(DOWNLOAD_DIR):
        for f in glob.glob(os.path.join(DOWNLOAD_DIR, "*")):
            try:
                os.remove(f)
            except Exception:
                pass
        print("    🗑️ Cleared temporary media cache in downloads/")


def run(target_genre=None):
    genre = (target_genre or get_selected_genre()).upper()
    date_tag = datetime.now().strftime("%Y%m%d_%H%M%S")
    date_display = datetime.now().strftime("%d %b %Y").upper()

    print(f"\n🚀 RUNNING ISOLATED MULTI-PLATFORM INTELLIGENCE PIPELINE FOR: [{genre}]")
    if LOCAL_TEST_MODE:
        print("🧪 MODE: LOCAL TEST (No Telegram/Instagram uploads; rendering all isolated platform exports)")

    history = load_posted_history()

    # 1. Multi-Tier Global Ingestion (RSS, APIs, NASA, Reddit, Hacker News, Hugging Face, arXiv)
    raw_stories = collect_all_sources(genre)
    if not raw_stories:
        print(f"[-] No stories harvested for {genre}.")
        return

    # 2. Semantic Clustering & Intelligence Enrichment
    print("\n🧠 Running Semantic Clustering & Virality Analysis...")
    enriched_stories = cluster_and_enrich_stories(raw_stories)

    # 2.4 Data Refinement Engine (5-Pillar Polish: Anti-Clickbait, Metrics, Quotes, OpenGraph Upgrades)
    print("💎 Refining High-Signal Stories (Metrics, Quotes, High-Res Assets, Anti-Clickbait)...")
    enriched_stories = batch_refine_high_signal_stories(enriched_stories)

    # 2.5 Chronological Story Arc Linking
    print("⏳ Linking Chronological Story Arcs & Historical Predecessors...")
    enriched_stories = link_chronological_story_arcs(enriched_stories)

    # 3. Monetization Tier Assignment (Top 10 vs Newsletter vs Archive)
    top_10, newsletter_stories, all_processed = assign_tiers(
        enriched_stories,
        history=history,
        max_top_10=10,
        max_newsletter=35
    )

    # 4. Zero-Waste Storage: Save 100% of data into the Permanent Vault
    print("\n💾 Preserving 100% of harvested intelligence into Tech Vault Database...")
    vault_result = save_stories_to_vault(all_processed)
    print(f"    ⭐ Vault update: {vault_result['inserted']} new stories indexed, {vault_result['updated']} updated (Total: {vault_result['total']})")

    if not top_10:
        print("[-] No qualifying stories found for top 10.")
        return

    # 4.5 Asset Verification Gatekeeper (Zero Missing Images Guarantee)
    from procedural_visual import ensure_story_visual
    for s in top_10:
        ensure_story_visual(s)

    # -------------------------------------------------------------
    # 5. PLATFORM 1: DEDICATED LINKEDIN EXECUTIVE DECK ENGINE
    # -------------------------------------------------------------
    print("\n💼 [PLATFORM 1: LINKEDIN] Rendering Isolated Executive Deck...")
    linkedin_pdf = build_linkedin_executive_deck(top_10, date_display, DIR_LINKEDIN)

    # -------------------------------------------------------------
    # 6. PLATFORM 2: DEDICATED INSTAGRAM CAROUSEL ENGINE
    # -------------------------------------------------------------
    print("\n📸 [PLATFORM 2: INSTAGRAM] Rendering Isolated Mobile Carousel...")
    ig_result = build_instagram_carousel(top_10, date_display, DIR_INSTAGRAM)

    # Record to 48h history only in production
    if not LOCAL_TEST_MODE:
        for story in top_10:
            history.append({
                "title": story.get("title", ""),
                "genre": genre,
                "timestamp": datetime.now().isoformat()
            })
        save_posted_history(history)

    # -------------------------------------------------------------
    # 7. PLATFORM 3: DEDICATED EMAIL NEWSLETTER ENGINE (BEEHIIV / SUBSTACK)
    # -------------------------------------------------------------
    print("\n📧 [PLATFORM 3: NEWSLETTER] Rendering Isolated Daily Email Digest...")
    digest_by_category = get_categorized_digest(hours=24, per_category_limit=4)
    newsletter_result = build_daily_newsletter(top_10, digest_by_category, date_display, DIR_NEWSLETTER)

    # -------------------------------------------------------------
    # 8. PLATFORM 4: DEDICATED X / TWITTER VIRAL THREAD ENGINE
    # -------------------------------------------------------------
    print("\n🐦 [PLATFORM 4: X / TWITTER] Rendering Isolated 10-Part Thread...")
    twitter_file = build_twitter_thread(top_10, date_display, DIR_TWITTER)

    # -------------------------------------------------------------
    # 9. PLATFORM 5: B2B EXECUTIVE INTELLIGENCE DOSSIER (PDF)
    # -------------------------------------------------------------
    print("\n📊 [PLATFORM 5: B2B INTELLIGENCE] Generating Executive Dossier PDF...")
    b2b_pdf = generate_b2b_executive_report()

    # -------------------------------------------------------------
    # 10. PLATFORM 6: TELEGRAM PRO PAID INTELLIGENCE FEED
    # -------------------------------------------------------------
    print("\n🔒 [PLATFORM 6: TELEGRAM PRO] Routing Real-Time Alerts & Managing Churn...")
    try:
        pro_stats = dispatch_high_signal_stories(all_processed, min_score=65)
        churn_stats = run_churn_cycle()
        print(f"    ⭐ Telegram Pro: {pro_stats['routed']} alerts routed, {churn_stats['processed']} churn checks.")
    except Exception as pro_err:
        print(f"    [-] Telegram Pro notice: {pro_err}")

    # -------------------------------------------------------------
    # 11. DISPATCH (LOCAL TEST MODE vs PRODUCTION)
    # -------------------------------------------------------------
    if LOCAL_TEST_MODE:
        print("\n" + "=" * 65)
        print("✅ LOCAL RUN COMPLETE — ALL PLATFORMS RENDERED ISOLATED ASSETS:")
        print(f"🔹 LinkedIn Platform   : {DIR_LINKEDIN}")
        print(f"    - PDF Deck         : {linkedin_pdf}")
        print(f"    - Post Copy        : {os.path.join(DIR_LINKEDIN, 'linkedin_post.txt')}")
        print(f"🔹 Instagram Platform  : {DIR_INSTAGRAM}")
        print(f"    - 11-Slide Images  : {ig_result['slides_folder']}")
        print(f"    - Caption          : {ig_result['caption_file']}")
        print(f"🔹 Newsletter Platform : {DIR_NEWSLETTER}")
        print(f"    - HTML Edition     : {newsletter_result['html']}")
        print(f"    - Markdown Edition : {newsletter_result['markdown']}")
        print(f"🔹 X / Twitter Platform: {DIR_TWITTER}")
        print(f"    - Numbered Thread  : {twitter_file}")
        print(f"🔹 B2B Intelligence    : {b2b_pdf}")
        print(f"🔹 Permanent DB Vault  : {os.path.join(DATA_DIR, 'tech_vault.db')}")
        print("=" * 65)
        return

    # Production Dispatch: Telegram
    dispatch_success = False
    slide_urls = []
    try:
        from telegram_bot import send_carousel_album
        dispatch_success, slide_urls = send_carousel_album(
            ig_result["slides_folder"],
            caption_text=ig_result["caption_text"],
            return_urls=True
        )
        print(f"✅ Delivered {len(slide_urls)}-slide [{genre}] carousel directly to Telegram.")
    except Exception as tg_err:
        print(f"[-] Telegram dispatch notice: {tg_err}")

    # Production Dispatch: Instagram
    try:
        from instagram_uploader import upload_carousel_and_update_bio
        print(f"[*] Dispatching [{genre}] carousel to Instagram @extrovertnerd...")
        ig_success = upload_carousel_and_update_bio(
            carousel_folder=ig_result["slides_folder"],
            caption=ig_result["caption_text"],
            genre=genre,
            max_slides=20,
            image_urls=slide_urls,
        )
        if ig_success:
            print("✅ Successfully published to Instagram & updated bio!")
    except Exception as ig_err:
        print(f"[-] Instagram dispatch notice: {ig_err}")

    # Production Dispatch: LinkedIn
    try:
        from platforms.linkedin.dispatcher import dispatch_linkedin_deck_and_post
        with open(os.path.join(DIR_LINKEDIN, "linkedin_post.txt"), "r", encoding="utf-8") as f:
            post_copy = f.read()
        li_res = dispatch_linkedin_deck_and_post(linkedin_pdf, post_copy, DIR_LINKEDIN)
        print(f"[*] LinkedIn Dispatch: {li_res['status']}")
    except Exception as li_err:
        print(f"[-] LinkedIn dispatch notice: {li_err}")

    # Production Dispatch: X / Twitter
    try:
        from platforms.twitter.dispatcher import dispatch_twitter_thread
        with open(twitter_file, "r", encoding="utf-8") as f:
            raw_content = f.read()
            tweets = [t.strip() for t in raw_content.split("─" * 40) if t.strip()]
        tw_res = dispatch_twitter_thread(tweets, DIR_TWITTER)
        print(f"[*] Twitter/X Dispatch: {tw_res['status']}")
    except Exception as tw_err:
        print(f"[-] Twitter dispatch notice: {tw_err}")

    # Production Dispatch: Newsletter
    try:
        from platforms.newsletter.dispatcher import dispatch_newsletter_edition
        with open(newsletter_result["html"], "r", encoding="utf-8") as f:
            html_content = f.read()
        subject = f"⚡ The Daily Byte ({date_display}): Top 10 Tech & AI Shifts"
        nl_res = dispatch_newsletter_edition(subject, html_content, DIR_NEWSLETTER)
        print(f"[*] Newsletter Dispatch: {nl_res['status']}")
    except Exception as nl_err:
        print(f"[-] Newsletter dispatch notice: {nl_err}")

    # Watchdog Heartbeat Update
    try:
        from watchdog import record_pipeline_heartbeat
        record_pipeline_heartbeat(status="SUCCESS", story_count=len(enriched_stories))
    except Exception as wd_err:
        print(f"[-] Watchdog telemetry notice: {wd_err}")


if __name__ == "__main__":
    try:
        run()
    except Exception as main_err:
        try:
            from watchdog import record_pipeline_heartbeat
            record_pipeline_heartbeat(status="FAILED", error=str(main_err))
        except Exception:
            pass
        raise main_err
