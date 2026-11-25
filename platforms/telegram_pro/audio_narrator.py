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
import requests
from typing import Dict, Any, List, Optional
from platforms.telegram_pro.config import TELEGRAM_PRO_BOT_TOKEN

TELEGRAM_API_BASE = "https://api.telegram.org/bot"
AUDIO_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "static", "audio")
os.makedirs(AUDIO_DIR, exist_ok=True)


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
    """Checks whether local TTS synthesis tools (say and ffmpeg) are available."""
    has_say = shutil.which("say") is not None
    has_ffmpeg = shutil.which("ffmpeg") is not None
    return has_say and has_ffmpeg


def generate_audio_file(script: str, output_mp3: str, voice: str = "Daniel") -> bool:
    """Generates an MP3 audio file from text using macOS neural TTS and ffmpeg."""
    if not is_synthesis_available():
        return False
    try:
        with tempfile.NamedTemporaryFile(suffix=".aiff", delete=False) as tmp_aiff:
            tmp_aiff_path = tmp_aiff.name

        # Synthesize to uncompressed AIFF first
        # Try requested voice, fall back to default if voice not found
        say_res = subprocess.run(["say", "-v", voice, "-o", tmp_aiff_path, script], capture_output=True)
        if say_res.returncode != 0:
            subprocess.run(["say", "-o", tmp_aiff_path, script], check=True)

        # Convert AIFF to optimized MP3 (64k CBR, 44.1kHz mono for high voice clarity and tiny file size)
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
            check=True
        )

        if os.path.exists(tmp_aiff_path):
            os.remove(tmp_aiff_path)

        return os.path.exists(output_mp3) and os.path.getsize(output_mp3) > 1000
    except Exception as e:
        print(f"[-] Audio synthesis error: {e}")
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
        sid = story.get("id") or str(abs(hash(title)))[:10]
        output_path = os.path.join(AUDIO_DIR, f"briefing_{sid[:12]}.mp3")

    success = generate_audio_file(script, output_path)
    return output_path if success else None


def synthesize_daily_briefing_audio(stories: List[Dict[str, Any]], output_path: Optional[str] = None) -> Optional[str]:
    """
    Synthesizes a 60-90 second daily morning executive podcast covering top breakthroughs.
    Returns path to MP3 file or None.
    """
    if not stories:
        return None

    script_parts = [
        "Good morning. Welcome to the ExtrovertNerd Daily Tech Intelligence Briefing. "
        "Here are today's top verified breakthroughs across artificial intelligence, cybersecurity, and deep infrastructure."
    ]

    for idx, s in enumerate(stories[:4]):
        title = clean_for_speech(s.get("title", ""))
        cat = clean_for_speech(s.get("category", "Technology"))
        summary = clean_for_speech(s.get("summary", ""))
        script_parts.append(f"Story number {idx + 1}, in {cat}: {title}. {summary}.")

    script_parts.append(
        "This concludes your ExtrovertNerd executive briefing. "
        "Download the full institutional PDF dossier directly from your Telegram terminal."
    )

    full_script = " ".join(script_parts)

    if not output_path:
        import time
        date_stamp = time.strftime("%Y%m%d")
        output_path = os.path.join(AUDIO_DIR, f"daily_pulse_{date_stamp}.mp3")

    success = generate_audio_file(full_script, output_path)
    return output_path if success else None


def send_telegram_audio(
    chat_id: Any,
    audio_path: str,
    caption: str = "",
    title: str = "ExtrovertNerd Audio Briefing",
    performer: str = "ExtrovertNerd Tech Intelligence"
) -> bool:
    """Dispatches an audio file as a music track / podcast episode to Telegram."""
    if not TELEGRAM_PRO_BOT_TOKEN or not chat_id or not os.path.exists(audio_path):
        return False
    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendAudio"
    try:
        with open(audio_path, "rb") as f:
            res = requests.post(
                url,
                data={
                    "chat_id": chat_id,
                    "caption": caption[:1020],
                    "title": title,
                    "performer": performer,
                    "parse_mode": "HTML"
                },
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
    if not TELEGRAM_PRO_BOT_TOKEN or not chat_id or not os.path.exists(audio_path):
        return False
    url = f"{TELEGRAM_API_BASE}{TELEGRAM_PRO_BOT_TOKEN}/sendVoice"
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
