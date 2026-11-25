import os
from PIL import Image
from procedural_visual import (
    generate_procedural_backdrop,
    ensure_story_visual,
    get_theme_for_category
)
from generator import build_carousel_slide
from config import DOWNLOAD_DIR, POSTS_DIR


def test_edge_cases():
    print("=" * 70)
    print("🧪 RUNNING COMPREHENSIVE IMAGE FALLBACK & ZERO-FAILURE AUDIT")
    print("=" * 70)

    # -------------------------------------------------------------
    # CASE 1: Story with completely absent image (image_path=None, image_url=None)
    # -------------------------------------------------------------
    print("\n[Case 1] Story with NO image (image_path=None, image_url=None):")
    story_no_img = {
        "id": "edge_case_cve_99",
        "title": "Critical Zero-Day CVE-2026-8819 Exposed in Enterprise VPN Routers",
        "summary": "Security researchers identified remote code execution flaw with CVSS 9.8 score affecting 40,000 corporate appliances worldwide.",
        "category": "Cybersecurity",
        "source": "BleepingComputer",
        "metrics": ["CVE-2026-8819", "CVSS 9.8", "40,000 appliances"],
        "image_url": None,
        "image_path": None
    }

    resolved_path = ensure_story_visual(story_no_img)
    print(f"  ✅ Fallback Path Generated : {resolved_path}")
    assert os.path.exists(resolved_path), "Fallback file was not created on disk"
    assert os.path.getsize(resolved_path) > 10000, "Fallback file is suspiciously small"

    with Image.open(resolved_path) as img:
        print(f"  ✅ Image Dimensions       : {img.size} (Full HD 2K)")
        assert img.size == (2160, 2700), f"Expected (2160, 2700), got {img.size}"

    # -------------------------------------------------------------
    # CASE 2: Story with corrupt / 0-byte image on disk
    # -------------------------------------------------------------
    print("\n[Case 2] Story with corrupt 0-byte image file on disk:")
    corrupt_file_path = os.path.join(DOWNLOAD_DIR, "corrupt_test_file.jpg")
    with open(corrupt_file_path, "wb") as f:
        f.write(b"")  # 0 bytes

    story_corrupt = {
        "id": "edge_case_corrupt_01",
        "title": "OpenAI Releases Frontier Reasoning Model Spec 4.5",
        "summary": "New model introduces native formal verification tools and +60% compute efficiency across 128k context.",
        "category": "AI & Innovation",
        "source": "TechCrunch",
        "metrics": ["+60% efficiency", "128k context"],
        "image_path": corrupt_file_path
    }

    healed_path = ensure_story_visual(story_corrupt)
    print(f"  ✅ Healed Corrupt Asset    : {healed_path}")
    assert os.path.exists(healed_path) and os.path.getsize(healed_path) > 10000, "Failed to self-heal corrupt file"

    # -------------------------------------------------------------
    # CASE 3: Story with missing local path (file deleted)
    # -------------------------------------------------------------
    print("\n[Case 3] Story pointing to non-existent deleted file:")
    story_deleted = {
        "id": "edge_case_deleted_02",
        "title": "Starship Super Heavy Flight 12 Successfully Reaches Orbital Velocity",
        "summary": "SpaceX achieves full booster catch and orbital payload simulated deployment over Indian Ocean.",
        "category": "Space & DeepTech",
        "source": "NASA SpaceFlight",
        "metrics": ["Flight 12", "Orbital Velocity"],
        "image_path": "/path/to/completely/deleted/ghost_file.jpg"
    }

    healed_deleted_path = ensure_story_visual(story_deleted)
    print(f"  ✅ Healed Deleted Asset    : {healed_deleted_path}")
    assert os.path.exists(healed_deleted_path), "Failed to heal deleted file"

    # -------------------------------------------------------------
    # CASE 4: End-to-End Instagram Carousel Slide Render with NO Image
    # -------------------------------------------------------------
    print("\n[Case 4] End-to-End Slide Rendering Engine with NO Image:")
    test_slide_out = os.path.join(POSTS_DIR, "test_render_no_image_slide.jpg")
    if os.path.exists(test_slide_out):
        os.remove(test_slide_out)

    story_render_test = {
        "id": "edge_case_render_03",
        "title": "Bending Spoons Acquires Mailchimp for $3.68B in Surprise M&A Deal",
        "summary": "Deal marks major European tech consolidation following Intuit's prior acquisition.",
        "category": "Business & Consumer Tech",
        "source": "TechCrunch",
        "metrics": ["$3.68B", "M&A"],
        "image_path": None  # Intentionally completely None
    }

    rendered_slide = build_carousel_slide(
        story=story_render_test,
        slide_index=1,
        total_slides=1,
        output_path=test_slide_out
    )
    print(f"  ✅ Rendered Slide File     : {rendered_slide}")
    assert os.path.exists(rendered_slide), "Slide file was not generated"

    with Image.open(rendered_slide) as slide_img:
        print(f"  ✅ Final Slide Dimensions  : {slide_img.size} (1080x1350 Standard)")
        assert slide_img.size == (1080, 1350), f"Expected (1080, 1350), got {slide_img.size}"
        
        # Verify that the slide is NOT a blank black box
        colors = slide_img.getcolors(maxcolors=100000)
        print(f"  ✅ Color Palette Richness  : {len(colors)} distinct color shades (Not a blank black box!)")
        assert len(colors) > 500, "Slide has insufficient color variance (might be pitch black)"

    print("\n" + "=" * 70)
    print("🎉 ALL 4 IMAGE FALLBACK EDGE CASES PASSED WITH 100% SUCCESS!")
    print("=" * 70)


if __name__ == "__main__":
    test_edge_cases()
