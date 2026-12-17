"""
ExtrovertNerd Audio Narration & Voice Briefing Engine
Synthesizes studio-grade 30-60 second spoken executive audio briefings and podcasts
from structured intelligence data for instant Telegram playback and offline listening.
"""

import os
import re
import json
import shutil
import tempfile
import subprocess
import urllib.parse
import requests
from typing import Dict, Any, List, Optional
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN

TELEGRAM_API_BASE = "https://api.telegram.org/bot"
AUDIO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "static", "audio")
os.makedirs(AUDIO_DIR, exist_ok=True)


def get_bot_token() -> str:
    """Dynamically resolves bot token from environment."""
    return (
        os.getenv("TELEGRAM_BOT_TOKEN")
        or os.getenv("TELEGRAM_PRO_BOT_TOKEN")
        or os.getenv("ELEGRAM_BOT_TOKEN")
        or ""
    ).strip()


def clean_for_speech(text: str) -> str:
    """Preprocesses text for natural, broadcast-grade speech synthesis."""
    if not text:
        return ""
    # Strip HTML tags
    clean = re.sub(r"<[^>]+>", " ", text)
    # Strip markdown syntax
    clean = re.sub(r"[*_`#~\[\]\(\)]", " ", clean)
    # Expand financial amounts ($10B -> 10 billion dollars, $500M -> 500 million dollars)
    clean = re.sub(r"\$(\d+(?:\.\d+)?)\s*B(?:illion)?\b", r"\1 billion dollars", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\$(\d+(?:\.\d+)?)\s*M(?:illion)?\b", r"\1 million dollars", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\$(\d+(?:\.\d+)?)\s*K\b", r"\1 thousand dollars", clean, flags=re.IGNORECASE)
    clean = re.sub(r"\$(\d+(?:\.\d+)?)", r"\1 dollars", clean)
    # Expand percentages
    clean = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1 percent", clean)
    # Expand CVEs
    clean = re.sub(r"\bCVE-(\d{4})-(\d+)\b", r"CVE \1 \2", clean, flags=re.IGNORECASE)
    # Clean multiple spaces and newlines
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def is_synthesis_available() -> bool:
    """Checks whether speech synthesis is available (True on all platforms via cloud TTS and local engine)."""
    return True


def generate_audio_file(script: str, output_mp3: str, voice: str = "Daniel") -> bool:
    """Generates an MP3 audio file from text.
    First tries macOS neural TTS + ffmpeg if locally available;
    falls back cleanly to HTTP cloud TTS stream for Linux, Render, and Docker.
    """
    if not script:
        return False

    os.makedirs(os.path.dirname(os.path.abspath(output_mp3)), exist_ok=True)

    # 1. Try local macOS say + ffmpeg if available
    if shutil.which("say") and shutil.which("ffmpeg"):
        tmp_aiff_path = ""
        try:
            with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as tmp_aiff:
                tmp_aiff_path = tmp_aiff.name

            say_res = subprocess.run(["say", "-v", voice, "-o", tmp_aiff_path, script], capture_output=True, timeout=20)
            if say_res.returncode != 0:
                subprocess.run(["say", "-o", tmp_aiff_path, script], check=True, timeout=20)

            subprocess.run(
                [
                    "ffmpeg", "-y",
                    "-i", tmp_aiff_path,
                    "-ac", "1",
                    "-ar", "44100",
                    "-c:a", "libmp3lame",
                    "-b:a", "64k",
                    output_mp3
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=30,
            )

            if os.path.exists(output_mp3) and os.path.getsize(output_mp3) > 1000:
                return True
        except Exception as e:
            print(f"[-] Local say/ffmpeg notice: {e}, using cloud TTS fallback...")
        finally:
            if tmp_aiff_path and os.path.exists(tmp_aiff_path):
                try:
                    os.remove(tmp_aiff_path)
                except OSError:
                    pass

    # 2. Universal cross-platform cloud TTS (works everywhere on Linux, Render, Docker)
    try:
        sentences = re.split(r'(?<=[.!?])\s+', script)
        chunks = []
        cur = ""
        for s in sentences:
            s = s.strip()
            if not s:
                continue
            if len(cur) + len(s) + 1 <= 150:
                cur = f"{cur} {s}".strip()
            else:
                if cur:
                    chunks.append(cur)
                if len(s) > 150:
                    words = s.split()
                    sub_cur = ""
                    for w in words:
                        if len(sub_cur) + len(w) + 1 <= 150:
                            sub_cur = f"{sub_cur} {w}".strip()
                        else:
                            if sub_cur:
                                chunks.append(sub_cur)
                            sub_cur = w
                    if sub_cur:
                        chunks.append(sub_cur)
                    cur = ""
                else:
                    cur = s
        if cur:
            chunks.append(cur)

        audio_bytes = bytearray()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        }
        for chunk in chunks:
            chunk = chunk.strip()
            if not chunk:
                continue
            tts_url = f"https://translate.google.com/translate_tts?ie=UTF-8&tl=en&client=tw-ob&q={urllib.parse.quote(chunk)}"
            resp = requests.get(tts_url, headers=headers, timeout=12)
            if resp.status_code == 200 and len(resp.content) > 100:
                audio_bytes.extend(resp.content)

        if len(audio_bytes) > 1000:
            with open(output_mp3, "wb") as f:
                f.write(audio_bytes)
            return True
    except Exception as e:
        print(f"[-] Cloud TTS synthesis error: {e}")

    return False


def synthesize_story_audio(story: Dict[str, Any], output_path: Optional[str] = None) -> Optional[str]:
    """
    Synthesizes a 30-45 second spoken executive audio briefing for an individual story.
    Returns the absolute path to the generated MP3 file, or None on failure.
    """
    title = clean_for_speech(story.get("title", ""))
    cat = clean_for_speech(story.get("category", "Technology"))
    summary = clean_for_speech(story.get("summary", ""))
    why = clean_for_speech(story.get("why_it_matters", ""))

    # Extract key developments if available
    key_devs = story.get("key_developments", [])
    if isinstance(key_devs, str):
        try:
            key_devs = json.loads(key_devs)
        except Exception:
            key_devs = []

    dev_text = ""
    if key_devs and isinstance(key_devs, list):
        clean_devs = [clean_for_speech(str(d)) for d in key_devs[:2]]
        dev_text = " Key details: " + ". ".join(clean_devs) + "."

    quote_text = ""
    quotes = story.get("key_quotes", [])
    if isinstance(quotes, str):
        try:
            quotes = json.loads(quotes)
        except Exception:
            quotes = []
    if quotes and len(quotes) > 0:
        clean_q = clean_for_speech(str(quotes[0]))
        if clean_q:
            quote_text = f" An executive noted: {clean_q}."

    script = (
        f"This is an ExtrovertNerd Tech Intelligence briefing. "
        f"In {cat}: {title}. "
        f"{summary}. "
        f"{dev_text}"
        f"{quote_text} "
        f"{f'Why this matters: {why}.' if why else ''} "
        f"Detailed metrics and the full dossier are available in the ExtrovertNerd terminal."
    )

    if not output_path:
        import re as _re
        sid = story.get("id") or str(abs(hash(title)))[:10]
        safe_sid = _re.sub(r"[^a-zA-Z0-9_-]", "", str(sid))[:16] or "story"
        output_path = os.path.join(AUDIO_DIR, f"briefing_{safe_sid}.mp3")

    success = generate_audio_file(script, output_path)
    return output_path if success else None


def synthesize_daily_briefing_audio(stories: List[Dict[str, Any]], output_path: Optional[str] = None) -> Optional[str]:
    """
    Synthesizes a 60-90 second daily morning executive podcast covering top breakthroughs across 5 sectors.
    Returns path to MP3 file or None. Caches the daily MP3 file to prevent re-synthesis overhead.
    """
    if not stories:
        return None

    if not output_path:
        import time
        date_stamp = time.strftime("%Y%m%d")
        output_path = os.path.join(AUDIO_DIR, f"daily_pulse_{date_stamp}.mp3")

    if os.path.exists(output_path) and os.path.getsize(output_path) > 1000:
        return output_path

    script_parts = [
        "Good morning. Welcome to the ExtrovertNerd Daily Tech Intelligence Briefing. "
        "Here are today's top verified breakthroughs across artificial intelligence, cybersecurity, startups, and deep infrastructure."
    ]

    for idx, s in enumerate(stories[:5]):
        sector = clean_for_speech(s.get("sector_label") or s.get("category", "Technology"))
        title = clean_for_speech(s.get("title", ""))
        summary = clean_for_speech(s.get("summary", ""))
        script_parts.append(f"Story number {idx + 1}, in {sector}: {title}. {summary}.")

    script_parts.append(
        "This concludes your ExtrovertNerd executive briefing. "
        "Download the full institutional PDF dossier directly from your Telegram terminal."
    )

    full_script = " ".join(script_parts)
    success = generate_audio_file(full_script, output_path)
    return output_path if success else None


def send_telegram_audio(
    chat_id: Any,
    audio_path: str,
    caption: str = "",
    title: str = "ExtrovertNerd Audio Briefing",
    performer: str = "ExtrovertNerd Tech Intelligence",
    reply_markup: Optional[Dict[str, Any]] = None
) -> bool:
    """Dispatches an audio file as a music track / podcast episode to Telegram."""
    token = get_bot_token()
    if not token or not chat_id or not os.path.exists(audio_path):
        return False
    url = f"{TELEGRAM_API_BASE}{token}/sendAudio"
    try:
        data_payload = {
            "chat_id": chat_id,
            "caption": caption[:1020],
            "title": title,
            "performer": performer,
            "parse_mode": "HTML"
        }
        if reply_markup:
            data_payload["reply_markup"] = json.dumps(reply_markup)
        with open(audio_path, "rb") as f:
            res = requests.post(
                url,
                data=data_payload,
                files={"audio": f},
                timeout=25
            )
        return res.status_code == 200
    except Exception as e:
        print(f"[-] Telegram audio dispatch error ({chat_id}): {e}")
        return False


def send_telegram_voice(
    chat_id: Any,
    audio_path: str,
    caption: str = ""
) -> bool:
    """Dispatches an audio file as a native waveform voice note in Telegram."""
    token = get_bot_token()
    if not token or not chat_id or not os.path.exists(audio_path):
        return False
    url = f"{TELEGRAM_API_BASE}{token}/sendVoice"
    try:
        with open(audio_path, "rb") as f:
            res = requests.post(
                url,
                data={
                    "chat_id": chat_id,
                    "caption": caption[:1020],
                    "parse_mode": "HTML"
                },
                files={"voice": f},
                timeout=25
            )
        return res.status_code == 200
    except Exception as e:
        print(f"[-] Telegram voice dispatch error ({chat_id}): {e}")
        return False
