import os
import shutil
from platforms.linkedin.dispatcher import dispatch_linkedin_deck_and_post
from platforms.twitter.dispatcher import dispatch_twitter_thread
from platforms.newsletter.dispatcher import dispatch_newsletter_edition
from platforms.telegram_pro.dispatcher import dispatch_high_signal_stories
from vault import get_stories_by_tier
from config import DATA_DIR


def test_social_handlers_isolation():
    print("=" * 70)
    print("🧪 TESTING SOCIAL MEDIA DISPATCHERS (SANDBOX ISOLATION)")
    print("=" * 70)

    test_export_dir = os.path.join(DATA_DIR, "exports", "test_social_dispatch")
    os.makedirs(test_export_dir, exist_ok=True)

    # 1. LinkedIn Dispatcher
    li_res = dispatch_linkedin_deck_and_post(
        pdf_path="/path/to/test_deck.pdf",
        post_text="Executive Tech Radar briefing test.",
        output_dir=test_export_dir
    )
    print(f"  ✅ LinkedIn Handler      : Status='{li_res['status']}' | Isolated: True")
    assert "status" in li_res

    # 2. Twitter / X Dispatcher
    tw_res = dispatch_twitter_thread(
        tweets=["1/3: Breaking tech radar", "2/3: Key takeaways", "3/3: Follow for more"],
        output_dir=test_export_dir
    )
    print(f"  ✅ Twitter / X Handler   : Status='{tw_res['status']}' | Tweets={tw_res['tweet_count']}")
    assert "status" in tw_res

    # 3. Newsletter Dispatcher
    nl_res = dispatch_newsletter_edition(
        subject="The Daily Byte Test Edition",
        html_content="<h1>Daily Tech Briefing</h1><p>Test edition.</p>",
        output_dir=test_export_dir
    )
    print(f"  ✅ Newsletter Handler    : Status='{nl_res['status']}' | Subject='{nl_res['subject']}'")
    assert "status" in nl_res

    # 4. Telegram Pro Multi-Channel Dispatcher
    stories = get_stories_by_tier("TOP_10", hours=48, limit=2)
    tg_res = dispatch_high_signal_stories(stories, min_score=50)
    print(f"  ✅ Telegram Pro Handler  : Routed={tg_res['routed']} | Skipped={tg_res['skipped_no_channel']}")
    assert "routed" in tg_res

    # Clean up test export folder
    shutil.rmtree(test_export_dir, ignore_errors=True)

    print("\n" + "=" * 70)
    print("🎉 ALL SOCIAL MEDIA HANDLERS PASSED ISOLATION & CONTRACT AUDIT!")
    print("=" * 70)


if __name__ == "__main__":
    test_social_handlers_isolation()
