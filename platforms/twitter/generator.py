import os
from datetime import datetime
from typing import List, Dict, Any
from config import PAGE_HANDLE


def build_twitter_thread(top_10: List[Dict[str, Any]], date_str: str, output_folder: str) -> str:
    """
    Renders an isolated, numbered, viral X/Twitter thread (12 tweets).
    Ready for copy-pasting or auto-dispatch via Buffer/Typefully/X API.
    """
    os.makedirs(output_folder, exist_ok=True)
    tweets = []

    # Tweet 1: Hook
    tweets.append(
        f"🚨 The 10 biggest things that happened in tech today ({date_str}):\n\n"
        f"A quick 2-minute breakdown so you don't have to scroll all day. 🧵👇"
    )

    # Tweets 2-11: Ranked Story breakdowns
    for idx, story in enumerate(top_10, start=1):
        title = story.get("title", "")
        summary = story.get("summary", "")
        source = story.get("source", "Tech Wire")
        link = story.get("link", "")
        why = story.get("why_it_matters", "")

        metrics = story.get("metrics", [])
        metric_str = f"📊 Metrics: {', '.join(metrics[:2])}\n\n" if metrics else ""

        tweet_body = f"{idx}/10: {title}\n\n"
        if metric_str:
            tweet_body += metric_str
        if why:
            tweet_body += f"💡 Why it matters: {why}\n\n"
        elif summary:
            tweet_body += f"{summary}\n\n"

        if link:
            tweet_body += f"🔗 {link}\n"
        tweet_body += f"via {source}"
        tweets.append(tweet_body.strip())

    # Tweet 12: CTA
    tweets.append(
        f"That's a wrap on today's tech briefing!\n\n"
        f"1. Follow {PAGE_HANDLE} for daily tech & AI radar updates.\n"
        f"2. Retweet the first tweet if you learned something new! 🔄"
    )

    thread_file = os.path.join(output_folder, "twitter_thread.txt")
    with open(thread_file, "w", encoding="utf-8") as f:
        f.write("\n\n" + "─" * 40 + "\n\n".join(tweets) + "\n")

    print(f"🐦 Twitter Thread generated: {thread_file}")
    return thread_file
