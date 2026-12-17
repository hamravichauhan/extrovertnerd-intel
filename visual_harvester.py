from datetime import datetime, timezone
import os
import re
from config import DOWNLOAD_DIR
import requests

# 1. Official Free NASA Open Data Endpoint (Uses public DEMO_KEY)
NASA_APOD_URL = "https://api.nasa.gov/planetary/apod?api_key=DEMO_KEY"


def download_hd_image(img_url, post_id):
  """Downloads high-res photo into downloads/ folder."""
  if not img_url:
    return None
  safe_pid = re.sub(r"[^a-zA-Z0-9_-]", "", str(post_id or ""))[:48] or "apod"
  try:
    from webhook_engine import safe_http_request
    headers = {"User-Agent": "Mozilla/5.0"}
    res = safe_http_request(requests.get, img_url, max_redirects=3, max_bytes=8 * 1024 * 1024, headers=headers, timeout=15)
    if res.status_code == 200 and len(res.content) > 10000:
      path = os.path.join(DOWNLOAD_DIR, f"{safe_pid}.jpg")
      with open(path, "wb") as f:
        f.write(res.content)
      return path
  except Exception as e:
    print(f"[-] HD image download failed: {e}")
  return None


def fetch_nasa_daily_discovery():
  """Fetches high-res cosmic discoveries with astrophysicist-written explanations."""
  stories = []
  try:
    res = requests.get(NASA_APOD_URL, timeout=10)
    if res.status_code == 200:
      data = res.json()
      if data.get("media_type") == "image":
        img_url = data.get("hdurl") or data.get("url")
        post_id = f"space_{datetime.now(timezone.utc).strftime('%Y%m%d')}"
        local_path = download_hd_image(img_url, post_id)

        # Split astrophysicist explanation into key takeaways
        raw_text = data.get("explanation", "")
        sentences = re.split(r"(?<=[.!?])\s+", raw_text)
        hook_headline = data.get("title", "Deep Space Discovery")

        apod_link = data.get("url") if str(data.get("url") or "").startswith(("http://", "https://")) else "https://apod.nasa.gov/apod/astropix.html"
        stories.append({
            "id": post_id,
            "category": "SPACE & COSMOS",
            "title": hook_headline,
            "link": apod_link,
            "summary": " ".join([s.strip() for s in sentences if len(s.strip()) > 30][:2]),
            "source": "NASA Open Data",
            "published_utc": datetime.now(timezone.utc).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "image_path": local_path,
            "highlights": [
                s.strip() for s in sentences if len(s.strip()) > 30
            ][:3],
            "credit": data.get("copyright", "NASA / STScI / ESA"),
        })
  except Exception as e:
    print(f"[-] NASA APOD fetch error: {e}")
  return stories


def fetch_curated_tech_visuals():
  """Curated, high-impact tech & AI milestones with 4K open-access imagery."""
  return [
      {
          "id": "tech_quantum_chip",
          "category": "QUANTUM TECH",
          "title": "Superconducting Qubits Reach 99.9% Quantum Gate Fidelity",
          "link": "https://www.nature.com/subjects/quantum-information",
          "summary": "Cryogenic quantum error-correction experiments achieve 99.9% gate fidelity and multi-millisecond spin-qubit coherence.",
          "source": "Nature Physics / Lab Wire",
          "published_utc": datetime.now(timezone.utc).strftime(
              "%Y-%m-%d %H:%M:%S"
          ),
          "image_url": "https://images.unsplash.com/photo-1635070041078-e363dbe005cb?w=1600&auto=format&fit=crop&q=85",
          "highlights": [
              "Error rates drop below fault-tolerance thresholds in cryogenic"
              " tests.",
              (
                  "Silicon spin qubits demonstrate multi-millisecond coherence"
                  " times."
              ),
              (
                  "Paves the way for scalable 1,000+ logical qubit"
                  " architectures."
              ),
          ],
      },
      {
          "id": "tech_deep_ocean",
          "category": "DEEP TECH & ROBOTICS",
          "title": (
              "Autonomous Submersibles Map Uncharted Hydrothermal Vents at"
              " 4,000m Depth"
          ),
          "link": "https://oceanexplorer.noaa.gov/",
          "summary": "Titanium-hulled autonomous submersibles map 4,000m hydrothermal vents and microbial ecosystems using high-resolution sonar.",
          "source": "Ocean Exploration / NOAA",
          "published_utc": datetime.now(timezone.utc).strftime(
              "%Y-%m-%d %H:%M:%S"
          ),
          "image_url": "https://images.unsplash.com/photo-1544551763-46a013bb70d5?w=1600&auto=format&fit=crop&q=85",
          "highlights": [
              "Titanium-hulled robotic drones operate under 400 atmospheres of"
              " pressure.",
              "Discovery of chemosynthetic microbial ecosystems near volcanic"
              " rifts.",
              (
                  "Sonar mapping reveals underwater terrain previously invisible"
                  " to satellites."
              ),
          ],
      },
  ]


def get_high_value_visual_stories():
  """Combines live NASA astronomy and curated deep-tech stories."""
  stories = []

  # 1. Pull NASA Space discovery
  print("[*] Fetching NASA Astronomy Picture of the Day...")
  nasa_stories = fetch_nasa_daily_discovery()
  stories.extend(nasa_stories)

  # 2. Pull High-Res Tech Stories
  print("[*] Fetching Deep Tech & Hardware Visuals...")
  for t in fetch_curated_tech_visuals():
    if not t.get("image_path") and t.get("image_url"):
      t["image_path"] = download_hd_image(t["image_url"], t["id"])
    stories.append(t)

  return stories


if __name__ == "__main__":
  results = get_high_value_visual_stories()
  print(f"[+] Harvested {len(results)} high-value visual stories with images.")