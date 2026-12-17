"""
Phase 3 Human Design Regression Suite for ExtrovertNerd (News_gen_new).
Verifies: plain editorial CSS tokens (no min-width:360px overflow, dark-mode surface overrides,
contrast tokens, compact placeholder art), simplified navigation (Pricing & Portal exposed),
accessibility (skip link, modal Escape/focus restoration, labels, role=tab, aria-live),
and restraint in UI copy.
"""

import atexit
import os
import shutil
import tempfile
import unittest

_TMP_DIR = tempfile.mkdtemp(prefix="en_phase3_design_")
os.environ.setdefault("EXTROVERTNERD_DATA_DIR", _TMP_DIR)
os.environ.setdefault("LOCAL_TEST_MODE", "true")
os.environ.setdefault("ENV", "dev")
atexit.register(shutil.rmtree, _TMP_DIR, True)

from fastapi.testclient import TestClient  # noqa: E402

import api  # noqa: E402
import vault  # noqa: E402


class TestExtrovertNerdPhase3HumanDesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        vault.init_vault()
        cls.client = TestClient(api.app)

    def test_01_editorial_css_dark_mode_and_responsive_rules(self):
        r_css = self.client.get("/static/terminal.css")
        self.assertEqual(r_css.status_code, 200)
        css = r_css.text
        self.assertNotIn("min-width: 360px", css)
        self.assertNotIn("backdrop-filter: blur", css)
        self.assertIn("--accent-dark: #b8401b", css)
        self.assertIn("[data-theme=\"dark\"] .pro-plan", css)
        self.assertIn(".technical-art:not(.has-cover)", css)
        self.assertIn(".skip-link", css)
        self.assertIn(".sr-only", css)

    def test_02_navigation_skip_link_modal_focus_and_home_copy(self):
        r_home = self.client.get("/")
        self.assertEqual(r_home.status_code, 200)
        html = r_home.text
        self.assertIn('class="skip-link" href="#main-content"', html)
        self.assertIn('id="mobileMenuBtn"', html)
        self.assertIn('aria-controls="mobileNav"', html)
        nav_part = html.split("</header>")[0]
        self.assertIn('href="/pricing"', nav_part)
        self.assertIn('href="/portal"', nav_part)
        self.assertNotIn("INTELLIGENCE TERMINAL", html)
        self.assertIn('role="tab"', html)
        self.assertIn('id="searchStatus" class="mono muted" aria-live="polite"', html)
        self.assertIn("openAccessibleModal", html)
        self.assertIn("e.key === 'Escape'", html)

    def test_03_forms_labels_and_subpage_accessibility(self):
        r_pricing = self.client.get("/pricing")
        self.assertEqual(r_pricing.status_code, 200)
        self.assertIn('for="proEmail"', r_pricing.text)
        self.assertIn('for="proTelegramId"', r_pricing.text)
        self.assertIn('id="proMsg" class="mono" aria-live="polite"', r_pricing.text)

        r_portal = self.client.get("/portal")
        self.assertEqual(r_portal.status_code, 200)
        self.assertNotIn("BESPOKE", r_portal.text)
        self.assertIn('for="loginEmail"', r_portal.text)
        self.assertIn('for="watchlistInput"', r_portal.text)
        self.assertIn('for="battlecardEntity"', r_portal.text)
        self.assertIn("_safeParseJson", r_portal.text)

        r_intel = self.client.get("/intel")
        self.assertEqual(r_intel.status_code, 200)
        self.assertIn('role="tablist"', r_intel.text)
        self.assertIn('for="dealMinFilter"', r_intel.text)
        self.assertIn('for="cveFilterInput"', r_intel.text)

        r_radar = self.client.get("/radar")
        self.assertEqual(r_radar.status_code, 200)
        self.assertNotIn("Unlock Pro channel", r_radar.text)


if __name__ == "__main__":
    unittest.main()
