import os
import math
import random
import hashlib
from PIL import Image, ImageDraw, ImageFont
from config import DOWNLOAD_DIR

VISUAL_SIZE = (1200, 1500)

CATEGORY_THEMES = {
    "AI & Innovation": {
        "bg_top": (10, 15, 30),
        "bg_bottom": (15, 23, 42),
        "accent": (56, 189, 248),      # Cyan
        "tag": "AI RESEARCH & MODELS"
    },
    "Cybersecurity": {
        "bg_top": (15, 23, 42),
        "bg_bottom": (2, 6, 23),
        "accent": (239, 68, 68),       # Crimson Red
        "tag": "SECURITY ADVISORY & CVE"
    },
    "Space & DeepTech": {
        "bg_top": (11, 15, 25),
        "bg_bottom": (17, 24, 39),
        "accent": (168, 85, 247),      # Purple / Cosmos
        "tag": "DEEPTECH & FRONTIER LABS"
    },
    "Dev & Cloud Infrastructure": {
        "bg_top": (15, 23, 42),
        "bg_bottom": (30, 41, 59),
        "accent": (34, 197, 94),       # Emerald Green
        "tag": "DEVELOPER & OPEN SOURCE"
    },
    "Quantum Tech": {
        "bg_top": (8, 14, 28),
        "bg_bottom": (2, 6, 23),
        "accent": (14, 165, 233),      # Sky Blue
        "tag": "QUANTUM COMPUTING"
    },
    "DEFAULT": {
        "bg_top": (15, 23, 42),
        "bg_bottom": (30, 41, 59),
        "accent": (56, 189, 248),
        "tag": "VERIFIED TECH INTELLIGENCE"
    }
}


def get_theme_for_category(category: str) -> dict:
    cat_lower = (category or "").lower()
    for key, theme in CATEGORY_THEMES.items():
        if key.lower() in cat_lower:
            return theme
    return CATEGORY_THEMES["DEFAULT"]


def generate_procedural_backdrop(category: str, title: str, story_id: str) -> str:
    """
    Generates a high-resolution, procedural visual background for stories
    that lack lead photography (e.g. arXiv papers, CVE alerts, Hacker News posts).
    Ensures zero high-value stories are discarded due to missing imagery.
    """
    os.makedirs(DOWNLOAD_DIR, exist_ok=True)
    out_path = os.path.join(DOWNLOAD_DIR, f"procedural_{story_id}.jpg")

    theme = get_theme_for_category(category)
    w, h = VISUAL_SIZE

    # 1. Base Gradient
    img = Image.new("RGB", (w, h), theme["bg_bottom"])
    draw = ImageDraw.Draw(img)

    for y in range(h):
        ratio = y / float(h)
        r = int(theme["bg_top"][0] * (1 - ratio) + theme["bg_bottom"][0] * ratio)
        g = int(theme["bg_top"][1] * (1 - ratio) + theme["bg_bottom"][1] * ratio)
        b = int(theme["bg_top"][2] * (1 - ratio) + theme["bg_bottom"][2] * ratio)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # 2. Procedural Geometric Tech Grid
    grid_spacing = 80
    grid_color = (theme["accent"][0], theme["accent"][1], theme["accent"][2], 18)
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ov_draw = ImageDraw.Draw(overlay)

    # Subtle horizontal & vertical perspective lines
    for x in range(0, w, grid_spacing):
        ov_draw.line([(x, 0), (x, h)], fill=grid_color, width=1)
    for y in range(0, h, grid_spacing):
        ov_draw.line([(0, y), (w, y)], fill=grid_color, width=1)

    # 3. Glowing Circuit Node Constellations
    seed_val = int(hashlib.md5(title.encode("utf-8")).hexdigest()[:8], 16)
    random.seed(seed_val)
    nodes = []
    for _ in range(16):
        nx = random.randint(100, w - 100)
        ny = random.randint(100, h - 100)
        nodes.append((nx, ny))
        # Draw glowing dot
        ov_draw.ellipse(
            [(nx - 4, ny - 4), (nx + 4, ny + 4)],
            fill=(theme["accent"][0], theme["accent"][1], theme["accent"][2], 140)
        )

    # Connect nearby nodes
    for i, n1 in enumerate(nodes):
        for n2 in nodes[i + 1:]:
            dist = math.hypot(n1[0] - n2[0], n1[1] - n2[1])
            if dist < 260:
                alpha = int(max(0, 100 * (1 - dist / 260)))
                ov_draw.line(
                    [n1, n2],
                    fill=(theme["accent"][0], theme["accent"][1], theme["accent"][2], alpha),
                    width=1
                )

    # 4. Central Hologram Framing Badge
    cx, cy = w // 2, h // 2 - 100
    ov_draw.rounded_rectangle(
        [(cx - 240, cy - 60), (cx + 240, cy + 60)],
        radius=12,
        fill=(theme["bg_top"][0], theme["bg_top"][1], theme["bg_top"][2], 200),
        outline=(theme["accent"][0], theme["accent"][1], theme["accent"][2], 120),
        width=2
    )

    # Merge overlay with base gradient
    final_img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    final_img.save(out_path, "JPEG", quality=92)
    return out_path


if __name__ == "__main__":
    path = generate_procedural_backdrop(
        "AI & Innovation",
        "Transformer Optimization in Distributed Compute Clusters",
        "test_arxiv_001"
    )
    print("Procedural Visual generated successfully at:", path)
    print("Size:", os.path.getsize(path), "bytes")
