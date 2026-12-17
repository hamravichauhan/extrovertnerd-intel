import os
import math
import random
import hashlib
from typing import List, Optional
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from config import DOWNLOAD_DIR

# Full 4:5 2K High-Definition dimensions for master Instagram & mobile carousels
VISUAL_SIZE = (2160, 2700)

CATEGORY_THEMES = {
    "AI & Innovation": {
        "bg_top": (8, 16, 32),
        "bg_bottom": (15, 23, 42),
        "accent": (56, 189, 248),       # Electric Cyan
        "secondary": (99, 102, 241),    # Indigo
        "tag": "AI RESEARCH & NEURAL MODELS",
        "icon": "🧠"
    },
    "Cybersecurity": {
        "bg_top": (24, 10, 16),
        "bg_bottom": (15, 23, 42),
        "accent": (239, 68, 68),        # Crimson Red
        "secondary": (244, 63, 94),     # Rose
        "tag": "SECURITY ADVISORY & ZERO-DAY",
        "icon": "🛡️"
    },
    "Space & DeepTech": {
        "bg_top": (15, 12, 34),
        "bg_bottom": (10, 14, 26),
        "accent": (168, 85, 247),       # Cosmic Violet
        "secondary": (192, 132, 252),   # Lilac
        "tag": "DEEP SPACE & FRONTIER LABS",
        "icon": "🚀"
    },
    "Gadgets & Consumer Hardware": {
        "bg_top": (28, 18, 8),
        "bg_bottom": (18, 20, 28),
        "accent": (245, 158, 11),       # Amber / Silicon Gold
        "secondary": (217, 119, 6),     # Bronze
        "tag": "SILICON & HARDWARE BENCHMARKS",
        "icon": "⚡"
    },
    "Silicon": {
        "bg_top": (28, 18, 8),
        "bg_bottom": (18, 20, 28),
        "accent": (245, 158, 11),
        "secondary": (217, 119, 6),
        "tag": "SEMICONDUCTOR & COMPUTE SPEC",
        "icon": "⚡"
    },
    "Dev & Cloud Infrastructure": {
        "bg_top": (10, 26, 20),
        "bg_bottom": (15, 23, 42),
        "accent": (34, 197, 94),        # Terminal Emerald
        "secondary": (16, 185, 129),    # Jade
        "tag": "DEVELOPER CLOUD & INFRA",
        "icon": "⚙️"
    },
    "CleanTech & Energy": {
        "bg_top": (8, 28, 28),
        "bg_bottom": (15, 23, 42),
        "accent": (20, 184, 166),       # Electric Teal
        "secondary": (45, 212, 191),    # Mint
        "tag": "CLEANTECH & EV MOBILITY",
        "icon": "🔋"
    },
    "Crypto & Web3": {
        "bg_top": (26, 14, 38),
        "bg_bottom": (15, 23, 42),
        "accent": (217, 70, 239),       # Fuchsia / Web3 Violet
        "secondary": (168, 85, 247),    # Purple
        "tag": "DECENTRALIZED PROTOCOLS & LEDGER",
        "icon": "🪙"
    },
    "Business & Consumer Tech": {
        "bg_top": (10, 20, 36),
        "bg_bottom": (15, 23, 42),
        "accent": (14, 165, 233),       # Sky Blue
        "secondary": (59, 130, 246),    # Royal Blue
        "tag": "VENTURE & STRATEGIC MOVES",
        "icon": "📈"
    },
    "Tech & Web Culture": {
        "bg_top": (12, 18, 30),
        "bg_bottom": (15, 23, 42),
        "accent": (56, 189, 248),
        "secondary": (99, 102, 241),
        "tag": "GLOBAL TECH PULSE & CULTURE",
        "icon": "🌐"
    },
    "DEFAULT": {
        "bg_top": (12, 18, 30),
        "bg_bottom": (15, 23, 42),
        "accent": (56, 189, 248),
        "secondary": (99, 102, 241),
        "tag": "VERIFIED TECH INTELLIGENCE",
        "icon": "📡"
    }
}


def load_procedural_font(size: int, bold: bool = False):
    """Loads verified system fonts across macOS and Linux/Ubuntu environments."""
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/HelveticaBold.ttc" if bold else "/System/Library/Fonts/Helvetica.ttc",
        "/Library/Fonts/Arial Bold.ttf" if bold else "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size=size, index=0)
            except Exception:
                try:
                    return ImageFont.truetype(p, size=size)
                except Exception:
                    continue
    return ImageFont.load_default()


def get_theme_for_category(category: str, title: str = "") -> dict:
    combined = f"{category or ''} {title or ''}".lower()
    
    # Priority keyword mapping
    if any(k in combined for k in ["cve-", "cvss", "security", "hacker", "vulnerability", "malware", "ransomware", "cyberattack"]):
        return CATEGORY_THEMES["Cybersecurity"]
    if any(k in combined for k in ["space", "nasa", "orbit", "satellite", "spacex", "astronomy", "cosmos", "rocket"]):
        return CATEGORY_THEMES["Space & DeepTech"]
    if any(k in combined for k in ["ai", "model", "llm", "neural", "deepseek", "openai", "claude", "anthropic", "gemini", "weights", "agent"]):
        return CATEGORY_THEMES["AI & Innovation"]
    if any(k in combined for k in ["chip", "gpu", "nvidia", "semiconductor", "tsmc", "intel", "snapdragon", "nanometer", "silicon"]):
        return CATEGORY_THEMES["Gadgets & Consumer Hardware"]
    if any(k in combined for k in ["crypto", "bitcoin", "ethereum", "web3", "token", "blockchain", "solana", "ledger"]):
        return CATEGORY_THEMES["Crypto & Web3"]
    if any(k in combined for k in ["ev", "battery", "tesla", "electric vehicle", "clean energy", "solar"]):
        return CATEGORY_THEMES["CleanTech & Energy"]
    if any(k in combined for k in ["funding", "valuation", "raises", "series a", "series b", "acquisition", "venture"]):
        return CATEGORY_THEMES["Business & Consumer Tech"]
    if any(k in combined for k in ["github", "developer", "open source", "linux", "cloud", "docker", "kubernetes"]):
        return CATEGORY_THEMES["Dev & Cloud Infrastructure"]

    for key, theme in CATEGORY_THEMES.items():
        if key.lower() in combined:
            return theme
    return CATEGORY_THEMES["DEFAULT"]


def generate_procedural_backdrop(
    category: str,
    title: str,
    story_id: str,
    metrics: Optional[List[str]] = None
) -> str:
    """
    Generates a museum-grade, high-definition 2160x2700 procedural editorial visual card.
    Guarantees that ANY story lacking lead photography (arXiv papers, CVE advisories,
    breaking filings, text threads) renders as an intentional, high-end graphic asset.
    """
    import re as _re
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    safe_sid = _re.sub(r"[^a-zA-Z0-9_-]", "", str(story_id or ""))[:48] or "card"
    out_path = os.path.join(DOWNLOAD_DIR, f"procedural_{safe_sid}.jpg")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 1000:
        return out_path

    theme = get_theme_for_category(category, title=title)
    w, h = VISUAL_SIZE

    # 1. Base Vertical Atmospheric Gradient
    img = Image.new("RGB", (w, h), theme["bg_bottom"])
    draw = ImageDraw.Draw(img)

    for y in range(h):
        ratio = y / float(h)
        # S-curve smooth interpolation
        smooth_ratio = ratio * ratio * (3 - 2 * ratio)
        r = int(theme["bg_top"][0] * (1 - smooth_ratio) + theme["bg_bottom"][0] * smooth_ratio)
        g = int(theme["bg_top"][1] * (1 - smooth_ratio) + theme["bg_bottom"][1] * smooth_ratio)
        b = int(theme["bg_top"][2] * (1 - smooth_ratio) + theme["bg_bottom"][2] * smooth_ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # 2. Atmospheric Radial Glow Layer in Upper Visual Half
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)

    cx, cy = w // 2, int(h * 0.35)
    max_radius = 800
    acc_r, acc_g, acc_b = theme["accent"]
    for r_step in range(max_radius, 0, -25):
        alpha = int(45 * (1 - (r_step / max_radius)) ** 1.8)
        ov_draw.ellipse(
            [(cx - r_step, cy - r_step), (cx + r_step, cy + r_step)],
            fill=(acc_r, acc_g, acc_b, alpha)
        )

    # 3. Technical Coordinate Grid Matrix & Perspective Lines
    grid_spacing = 120
    grid_color = (acc_r, acc_g, acc_b, 16)
    
    # Grid lines
    for x in range(0, w, grid_spacing):
        ov_draw.line([(x, 0), (x, int(h * 0.72))], fill=grid_color, width=2)
    for y in range(0, int(h * 0.72), grid_spacing):
        ov_draw.line([(0, y), (w, y)], fill=grid_color, width=2)

    # Crosshair Reticles (+) at selected grid intersections
    reticle_color = (acc_r, acc_g, acc_b, 40)
    font_telemetry = load_procedural_font(size=28, bold=True)
    
    for rx in range(grid_spacing * 2, w - grid_spacing, grid_spacing * 3):
        for ry in range(grid_spacing * 2, int(h * 0.65), grid_spacing * 3):
            arm = 12
            ov_draw.line([(rx - arm, ry), (rx + arm, ry)], fill=reticle_color, width=2)
            ov_draw.line([(rx, ry - arm), (rx, ry + arm)], fill=reticle_color, width=2)

    # 4. Deterministic Glowing Constellation Network
    # Hash seed guarantees the exact same visual constellation if re-rendered
    seed_hash = hashlib.sha256(title.encode("utf-8")).hexdigest()
    seed_val = int(seed_hash[:8], 16)
    random.seed(seed_val)

    nodes = []
    num_nodes = 22
    for _ in range(num_nodes):
        nx = random.randint(180, w - 180)
        ny = random.randint(180, int(h * 0.62))
        nodes.append((nx, ny))

        # Node core dot
        dot_radius = random.choice([4, 6, 8])
        ov_draw.ellipse(
            [(nx - dot_radius, ny - dot_radius), (nx + dot_radius, ny + dot_radius)],
            fill=(acc_r, acc_g, acc_b, 180)
        )
        # Soft outer halo
        ov_draw.ellipse(
            [(nx - dot_radius * 3, ny - dot_radius * 3), (nx + dot_radius * 3, ny + dot_radius * 3)],
            fill=(acc_r, acc_g, acc_b, 35)
        )

    # Connect nearby nodes with energy lines
    for i, n1 in enumerate(nodes):
        for n2 in nodes[i + 1:]:
            dist = math.hypot(n1[0] - n2[0], n1[1] - n2[1])
            if dist < 420:
                line_alpha = int(max(0, 110 * (1 - dist / 420)))
                ov_draw.line(
                    [n1, n2],
                    fill=(acc_r, acc_g, acc_b, line_alpha),
                    width=2
                )

    # 5. Tactical Glassmorphic Telemetry Card (Upper Visual Anchor)
    badge_w, badge_h = 1000, 320
    bx1, by1 = (w - badge_w) // 2, int(h * 0.22)
    bx2, by2 = bx1 + badge_w, by1 + badge_h

    # Card background (dark glass)
    ov_draw.rounded_rectangle(
        [(bx1, by1), (bx2, by2)],
        radius=24,
        fill=(10, 14, 24, 215),
        outline=(acc_r, acc_g, acc_b, 140),
        width=3
    )

    # Inner decorative accent stripe
    ov_draw.line([(bx1 + 30, by1 + 75), (bx2 - 30, by1 + 75)], fill=(acc_r, acc_g, acc_b, 60), width=2)

    # Top Pill Category Tag
    font_tag = load_procedural_font(size=38, bold=True)
    tag_text = f"{theme['icon']}  {theme['tag']}"
    ov_draw.text((bx1 + 40, by1 + 25), tag_text, font=font_tag, fill=(acc_r, acc_g, acc_b, 255))

    # Telemetry code (deterministic hex signature)
    telemetry_code = f"SPEC // {seed_hash[:12].upper()}  •  INTELLIGENCE VERIFIED"
    font_code = load_procedural_font(size=26, bold=False)
    ov_draw.text((bx1 + 42, by1 + 95), telemetry_code, font=font_code, fill=(148, 163, 184, 200))

    # Metric Highlight Readout if metrics exist
    if metrics:
        metric_str = "   |   ".join(metrics[:3])
        font_metrics = load_procedural_font(size=44, bold=True)
        ov_draw.rounded_rectangle(
            [(bx1 + 35, by1 + 160), (bx2 - 35, by1 + 265)],
            radius=14,
            fill=(acc_r, acc_g, acc_b, 35),
            outline=(acc_r, acc_g, acc_b, 160),
            width=2
        )
        ov_draw.text((bx1 + 60, by1 + 190), f"📊 {metric_str}", font=font_metrics, fill=(248, 250, 252, 255))
    else:
        # Default Architectural Seal
        font_sub = load_procedural_font(size=34, bold=True)
        ov_draw.text((bx1 + 42, by1 + 175), "PROPRIETARY RADAR BRIEFING", font=font_sub, fill=(248, 250, 252, 240))
        font_sub2 = load_procedural_font(size=28, bold=False)
        ov_draw.text((bx1 + 42, by1 + 230), "Continuous Algorithmic Market & Engineering Tracking", font=font_sub2, fill=(148, 163, 184, 180))

    # 6. Composite Layers and Output
    img_rgba = img.convert("RGBA")
    composited = Image.alpha_composite(img_rgba, overlay)
    final_img = composited.convert("RGB")
    final_img.save(out_path, "JPEG", quality=95, optimize=True)
    img.close()
    overlay.close()
    img_rgba.close()
    composited.close()
    final_img.close()
    return out_path


def ensure_story_visual(story: dict) -> str:
    # Self-healing visual guarantee.
    # Checks if a story image_path is valid, exists on disk, and is > 1KB.
    # If missing, broken, or corrupt: generates a procedural visual and sets story['image_path'].
    img_path = story.get("image_path")
    if img_path and os.path.exists(img_path) and os.path.getsize(img_path) > 1000:
        try:
            with Image.open(img_path) as test_img:
                test_img.verify()
            return img_path
        except Exception:
            pass  # Corrupt image, proceed to generate procedural fallback

    uid = str(story.get("id") or hashlib.md5(story.get("title", "fallback").encode()).hexdigest()[:12])

    # On-demand remote image download only when a visual asset is actually needed
    img_url = story.get("image_url") or story.get("lead_image_url")
    if img_url and isinstance(img_url, str) and img_url.startswith(("http://", "https://")):
        try:
            from scraper import download_media_file
            dl_path = download_media_file(img_url, uid)
            if dl_path and os.path.exists(dl_path) and os.path.getsize(dl_path) > 1000:
                with Image.open(dl_path) as test_img:
                    test_img.verify()
                story["image_path"] = dl_path
                return dl_path
        except Exception:
            pass

    # Generate bespoke procedural fallback
    cat = story.get("category", "DEFAULT")
    title = story.get("title", "")
    metrics = story.get("metrics", [])

    procedural_path = generate_procedural_backdrop(cat, title, uid, metrics=metrics)
    story["image_path"] = procedural_path
    return procedural_path


if __name__ == "__main__":
    test_path = generate_procedural_backdrop(
        category="AI & Innovation",
        title="DeepSeek-R1 Architecture and Multi-Head Latent Attention Scaling",
        story_id="test_ai_r1",
        metrics=["671B params", "128k context", "99.4% benchmark"]
    )
    print("✅ Master Procedural Visual generated at:", test_path)
    print("   Dimensions:", Image.open(test_path).size)
    print("   File Size :", os.path.getsize(test_path), "bytes")
