import importlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import unittest
import urllib.parse
import xml.etree.ElementTree as ET


class SeoAndStructuredDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(prefix="extrovertnerd_seo_test_")
        cls._orig_data_dir = os.environ.get("EXTROVERTNERD_DATA_DIR")
        cls._orig_local_mode = os.environ.get("LOCAL_TEST_MODE")
        cls._orig_ledger_db = os.environ.get("LEDGER_DB_PATH")
        cls._orig_portal = os.environ.get("PUBLIC_PORTAL_URL")

        cls._owns_data_dir = not bool(cls._orig_data_dir)
        if cls._owns_data_dir:
            os.environ["EXTROVERTNERD_DATA_DIR"] = cls._tmp.name
        os.environ["LOCAL_TEST_MODE"] = "true"
        os.environ["PUBLIC_PORTAL_URL"] = "https://extrovertnerd.ravichauhanbhai26.workers.dev"

        cls.ledger_db_path = os.path.join(cls._tmp.name, "promise_ledger.db")
        os.environ["LEDGER_DB_PATH"] = cls.ledger_db_path

        news_dir = os.path.dirname(os.path.abspath(__file__))
        ledger_dir = os.path.abspath(os.path.join(news_dir, "..", "Tech_Promise_Ledger"))

        if news_dir not in sys.path:
            sys.path.insert(0, news_dir)
        import vault
        vault.init_vault()

        conn = vault.get_db_connection()
        cls.story_id = "seo_story_001"
        cls.cve_story_id = "seo_cve_001"
        cls.thin_story_id = "seo_thin_002"
        cls.arc_id = "arc_seo_1"
        cls.cve_id = "CVE-2026-9999"
        cls.entity_name = "OpenAI & Research"
        conn.execute(
            """
            INSERT OR REPLACE INTO stories (
                id, title, link, source, category, summary, why_it_matters,
                image_url, virality_score, primary_entity, harvested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cls.story_id,
                "OpenAI announces next-gen reasoning weights schedule",
                "https://example.com/openai-schedule",
                "ExampleWire",
                "AI",
                "OpenAI outlines public release timeline for reasoning weights and pricing updates.",
                "Establishes falsifiable delivery milestones across developer APIs.",
                "https://example.com/img.jpg",
                92,
                cls.entity_name,
                "2026-12-01T12:00:00+00:00",
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stories (
                id, title, link, source, category, summary, why_it_matters,
                image_url, virality_score, primary_entity, harvested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cls.cve_story_id,
                f"Critical OpenAI SDK auth flaw tracked as {cls.cve_id}",
                "https://example.com/cve-9999",
                "SecurityWire",
                "Cybersecurity",
                f"Patch released for {cls.cve_id} affecting OpenAI enterprise gateway tokens.",
                "Requires immediate token rotation on affected gateways.",
                "",
                88,
                "OpenAI",
                "2026-12-05T10:00:00+00:00",
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO stories (
                id, title, link, source, category, summary, why_it_matters,
                image_url, virality_score, primary_entity, harvested_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cls.thin_story_id,
                "Minor SDK patch note released",
                "https://example.com/thin",
                "RandomBlog",
                "Tech",
                "Brief patch release.",
                "",
                "",
                30,
                "Technology Ecosystem",
                "2026-12-02T09:00:00+00:00",
            ),
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO story_arcs (
                arc_id, arc_title, primary_entity, event_type, chapter_count, first_seen, last_updated, timeline_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cls.arc_id,
                "OpenAI Open-Weights Rollout Saga",
                "OpenAI",
                "release",
                2,
                "2026-12-01T12:00:00+00:00",
                "2026-12-05T10:00:00+00:00",
                json.dumps([
                    {"story_id": cls.story_id, "title": "OpenAI announces next-gen reasoning weights schedule", "date": "2026-12-01", "source": "ExampleWire"},
                    {"story_id": cls.cve_story_id, "title": f"Critical OpenAI SDK auth flaw tracked as {cls.cve_id}", "date": "2026-12-05", "source": "SecurityWire"},
                ]),
            ),
        )
        conn.commit()
        conn.close()

        import api as news_api
        cls.news_api = news_api
        cls.news_api._HTML_PAGE_CACHE.clear()

        from fastapi.testclient import TestClient
        cls.news_client = TestClient(cls.news_api.app)

        # Load isolated Tech_Promise_Ledger app in clean module namespace
        saved_modules = {}
        for mod_name in list(sys.modules):
            if mod_name in ("config", "db", "app", "cards", "extractor", "hf_sync", "insights", "mcp_tools", "receipts", "scanner", "semantic", "sync_engine", "verdicts"):
                saved_modules[mod_name] = sys.modules.pop(mod_name)
        sys.path.insert(0, ledger_dir)
        try:
            import db as ledger_db
            ledger_db.init_db()
            lconn = ledger_db.get_db_connection()
            lconn.execute(
                "INSERT OR IGNORE INTO entities (slug, name, aliases, entity_type, country, region, tracked) VALUES (?, ?, ?, ?, ?, ?, 1)",
                ("openai", "OpenAI", '["OpenAI"]', "lab", "US", "North America"),
            )
            lconn.execute(
                "INSERT OR IGNORE INTO entities (slug, name, aliases, entity_type, country, region, tracked) VALUES (?, ?, ?, ?, ?, ?, 1)",
                ("anthropic", "Anthropic", '["Anthropic"]', "lab", "US", "North America"),
            )
            ent_row = lconn.execute("SELECT id FROM entities WHERE slug = 'openai'").fetchone()
            ent_id = ent_row["id"]
            lconn.execute(
                """
                INSERT INTO entity_claims (
                    entity_id, claim_type, claim_text, quote, speaker,
                    source_url, claim_date, first_seen_at, deadline, deadline_basis,
                    content_hash, extractor_model, extractor_conf, review_status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'approved', ?)
                """,
                (
                    ent_id,
                    "ship_date",
                    "OpenAI will ship open-weight reasoning model by Q2 2026",
                    "We will ship an open-weight reasoning model before the end of Q2 2026.",
                    "Sam Altman",
                    "https://example.com/openai-promise",
                    "2026-01-15",
                    "2026-01-15T08:00:00+00:00",
                    "2026-06-30",
                    "stated",
                    "seo_hash_001",
                    "gemini-2.5-flash",
                    0.96,
                    "2026-01-15T08:05:00+00:00",
                ),
            )
            cls.claim_id = lconn.execute("SELECT id FROM entity_claims WHERE content_hash = 'seo_hash_001'").fetchone()["id"]
            lconn.execute(
                """
                INSERT INTO claim_receipts (
                    claim_id, receipt_type, stance, summary, source_url, observed_at, created_at
                ) VALUES (?, 'github', 'supports', 'Weights published on GitHub & HF.', 'https://github.com/openai/example', '2026-06-20', '2026-06-20T10:00:00+00:00')
                """,
                (cls.claim_id,),
            )
            rid = lconn.execute("SELECT id FROM claim_receipts WHERE claim_id = ?", (cls.claim_id,)).fetchone()["id"]
            lconn.execute(
                """
                INSERT INTO claim_verdicts (
                    claim_id, verdict, rationale, receipt_ids, proposed_by, reviewed_by, reviewed_at, published, created_at
                ) VALUES (?, 'kept', 'Shipped within stated Q2 deadline.', ?, 'gemini', 'admin', '2026-06-21T00:00:00+00:00', 1, '2026-06-21T00:00:00+00:00')
                """,
                (cls.claim_id, json.dumps([rid])),
            )
            lconn.commit()
            lconn.close()

            import app as ledger_app_mod
            cls.ledger_app = ledger_app_mod.app
            cls.ledger_client = TestClient(cls.ledger_app)
        finally:
            if ledger_dir in sys.path:
                sys.path.remove(ledger_dir)
            # Restore News_gen_new modules cleanly for other test suites in same process
            for mod_name in ("config", "db", "app", "cards", "extractor", "hf_sync", "insights", "mcp_tools", "receipts", "scanner", "semantic", "sync_engine", "verdicts"):
                sys.modules.pop(mod_name, None)
            sys.modules.update(saved_modules)

    @classmethod
    def tearDownClass(cls):
        try:
            import vault
            conn = vault.get_db_connection()
            conn.execute("DELETE FROM stories WHERE id IN (?, ?, ?)", (cls.story_id, cls.cve_story_id, cls.thin_story_id))
            conn.execute("DELETE FROM story_arcs WHERE arc_id = ?", (cls.arc_id,))
            conn.commit()
            conn.close()
            cls.news_api._HTML_PAGE_CACHE.clear()
            cls.news_api._PUBLIC_FEED_CACHE.clear()
            cls.news_api._SITEMAP_CACHE.update({"ts": 0.0, "key": "", "xml": ""})
        except Exception:
            pass
        for k, prev in (
            ("EXTROVERTNERD_DATA_DIR", cls._orig_data_dir),
            ("LOCAL_TEST_MODE", cls._orig_local_mode),
            ("LEDGER_DB_PATH", cls._orig_ledger_db),
            ("PUBLIC_PORTAL_URL", cls._orig_portal),
        ):
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        cls._tmp.cleanup()

    def _extract_json_ld(self, html_text: str):
        blocks = re.findall(
            r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
            html_text,
            flags=re.DOTALL | re.IGNORECASE,
        )
        return [json.loads(b.strip()) for b in blocks]

    def _assert_meta_description_and_canonical(self, html_text: str, expected_canonical: str):
        desc_m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']*)["\']', html_text, re.I)
        self.assertIsNotNone(desc_m, "Missing <meta name='description'>")
        self.assertTrue(len(desc_m.group(1).strip()) >= 30, f"Meta description too short: {desc_m.group(1)!r}")

        canon_m = re.search(r'<link\s+rel=["\']canonical["\']\s+href=["\']([^"\']+)["\']', html_text, re.I)
        self.assertIsNotNone(canon_m, "Missing <link rel='canonical'>")
        self.assertEqual(canon_m.group(1), expected_canonical)
        self.assertNotIn("?", canon_m.group(1))

        og_site = re.search(r'<meta\s+property=["\']og:site_name["\']\s+content=["\']ExtrovertNerd["\']', html_text, re.I)
        self.assertIsNotNone(og_site, "Missing og:site_name=ExtrovertNerd")

    def test_robots_txt(self):
        res = self.news_client.get("/robots.txt", headers={"Host": "extrovertnerd.ravichauhanbhai26.workers.dev"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/plain", res.headers.get("content-type", ""))
        self.assertIn("User-agent: *", res.text)
        self.assertIn("Allow: /", res.text)
        self.assertIn("Disallow: /portal", res.text)
        self.assertIn("Disallow: /api/", res.text)
        self.assertIn("Sitemap: https://extrovertnerd.ravichauhanbhai26.workers.dev/sitemap.xml", res.text)

    def test_sitemap_xml_valid_and_complete(self):
        res = self.news_client.get("/sitemap.xml", headers={"Host": "extrovertnerd.ravichauhanbhai26.workers.dev"})
        self.assertEqual(res.status_code, 200)
        self.assertIn("application/xml", res.headers.get("content-type", ""))
        root = ET.fromstring(res.text)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in root.findall("sm:url/sm:loc", ns)]
        base = "https://extrovertnerd.ravichauhanbhai26.workers.dev"
        for static_path in ("/", "/intel", "/arcs", "/radar", "/ledger", "/ledger/insights", "/ledger/compare", "/ledger/methodology", "/pricing", "/docs"):
            self.assertIn(f"{base}{static_path}", locs)
        self.assertIn(f"{base}/story/{self.story_id}", locs)
        self.assertIn(f"{base}/story/{self.cve_story_id}", locs)
        self.assertNotIn(f"{base}/story/{self.thin_story_id}", locs)
        self.assertIn(f"{base}/arc/{self.arc_id}", locs)
        self.assertIn(f"{base}/cve/{self.cve_id}", locs)
        encoded_ent = urllib.parse.quote(self.entity_name, safe="")
        self.assertIn(f"{base}/entity/{encoded_ent}", locs)
        self.assertIn(f"{base}/ledger/entity/openai", locs)
        self.assertIn(f"{base}/ledger/claim/{self.claim_id}", locs)
        self.assertIn(f"{base}/ledger/country/usa", locs)
        self.assertIn(f"{base}/ledger/sector/ai-labs", locs)
        self.assertTrue(
            f"{base}/ledger/compare/openai-vs-anthropic" in locs
            or f"{base}/ledger/compare/anthropic-vs-openai" in locs
        )

    def test_extrovertnerd_pages_metadata_canonical_and_json_ld(self):
        base = "https://extrovertnerd.ravichauhanbhai26.workers.dev"
        canon_headers = {"Host": "extrovertnerd.ravichauhanbhai26.workers.dev"}

        home = self.news_client.get("/?q=test", headers=canon_headers)
        self.assertEqual(home.status_code, 200)
        self._assert_meta_description_and_canonical(home.text, f"{base}/")
        self.assertNotIn('<meta name="robots" content="noindex, follow">', home.text)
        home_ld = self._extract_json_ld(home.text)
        types = {d.get("@type") for d in home_ld}
        self.assertIn("WebSite", types)
        self.assertIn("Organization", types)
        org_ld = next(d for d in home_ld if d.get("@type") == "Organization")
        self.assertEqual(org_ld.get("name"), "ExtrovertNerd")
        self.assertIn("ExtrovertNerd Tech Intelligence", org_ld.get("alternateName", []))
        self.assertIn("https://www.youtube.com/@theextrovertnerd", org_ld.get("sameAs", []))

        intel = self.news_client.get("/intel?sector=ai", headers=canon_headers)
        self.assertEqual(intel.status_code, 200)
        self._assert_meta_description_and_canonical(intel.text, f"{base}/intel")
        self.assertIn('href="/ledger"', intel.text)
        self.assertIn('href="/arcs"', intel.text)
        self.assertIn('href="/radar"', intel.text)

        for path in ("/arcs", "/radar", "/pricing"):
            r = self.news_client.get(path, headers=canon_headers)
            self.assertEqual(r.status_code, 200)
            self._assert_meta_description_and_canonical(r.text, f"{base}{path}")

        enc_ent = urllib.parse.quote(self.entity_name, safe="")
        ent_res = self.news_client.get(f"/entity/{enc_ent}?tab=timeline", headers=canon_headers)
        self.assertEqual(ent_res.status_code, 200)
        self._assert_meta_description_and_canonical(ent_res.text, f"{base}/entity/{enc_ent}")

        story_res = self.news_client.get(f"/story/{self.story_id}?utm_source=test", headers=canon_headers)
        self.assertEqual(story_res.status_code, 200)
        self._assert_meta_description_and_canonical(story_res.text, f"{base}/story/{self.story_id}")
        self.assertIn('property="og:title"', story_res.text)
        self.assertIn('property="og:image" content="https://', story_res.text)
        self.assertIn('name="twitter:card"', story_res.text)
        story_ld = self._extract_json_ld(story_res.text)
        article_ld = next((d for d in story_ld if d.get("@type") in ("NewsArticle", "TechArticle")), None)
        self.assertIsNotNone(article_ld)
        self.assertTrue(article_ld.get("image"))
        self.assertIn("dateModified", article_ld)

        # CVE story verifies cross-linking to Ledger + CVE + absolute fallback logo og:image
        cve_story_res = self.news_client.get(f"/story/{self.cve_story_id}", headers=canon_headers)
        self.assertEqual(cve_story_res.status_code, 200)
        self.assertIn(f'property="og:image" content="{base}/static/logo.jpg"', cve_story_res.text)
        self.assertIn('/ledger/entity/openai', cve_story_res.text)
        self.assertIn(f'/cve/{self.cve_id}', cve_story_res.text)

        # Thin single-source story gets noindex, follow to protect crawl budget
        thin_res = self.news_client.get(f"/story/{self.thin_story_id}", headers=canon_headers)
        self.assertEqual(thin_res.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex, follow">', thin_res.text)

        # Crawlable /arc/{arc_id} & /cve/{cve_id} pages
        arc_res = self.news_client.get(f"/arc/{self.arc_id}", headers=canon_headers)
        self.assertEqual(arc_res.status_code, 200)
        self._assert_meta_description_and_canonical(arc_res.text, f"{base}/arc/{self.arc_id}")
        arc_ld = self._extract_json_ld(arc_res.text)
        self.assertTrue(any(d.get("@type") == "CollectionPage" for d in arc_ld))

        cve_res = self.news_client.get("/cve/cve-2026-9999", headers=canon_headers)
        self.assertEqual(cve_res.status_code, 200)
        self._assert_meta_description_and_canonical(cve_res.text, f"{base}/cve/{self.cve_id}")
        self.assertIn('/ledger/entity/openai', cve_res.text)
        cve_ld = self._extract_json_ld(cve_res.text)
        self.assertTrue(any(d.get("@type") == "TechArticle" for d in cve_ld))

        # IndexNow key route & admin guard
        self.assertEqual(self.news_client.get("/indexnow-key.txt").status_code, 404)
        os.environ["INDEXNOW_KEY"] = "abc12345testkey"
        try:
            idx_res = self.news_client.get("/indexnow-key.txt")
            self.assertEqual(idx_res.status_code, 200)
            self.assertEqual(idx_res.text, "abc12345testkey")
        finally:
            os.environ.pop("INDEXNOW_KEY", None)
        self.assertIn(
            self.news_client.post("/api/v1/admin/indexnow/submit", json={"urls": ["/"]}).status_code,
            (401, 403),
        )

        # Core keyword overlap across <title>, <meta description>, and <h1>/<h2>
        home_low = home.text.lower()
        title_m = re.search(r"<title>(.*?)</title>", home_low, re.S)
        desc_m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']*)["\']', home_low)
        headings_txt = " ".join(re.findall(r"<h[12][^>]*>(.*?)</h[12]>", home_low, re.S))
        for kw in ("ai", "cloud", "signals", "tech", "intelligence"):
            self.assertIn(kw, title_m.group(1))
            self.assertIn(kw, desc_m.group(1))
            self.assertIn(kw, headings_txt)

        # Optimized 70x70 brand logo & explicit dimensions
        self.assertIn('src="/static/logo-70.jpg" width="35" height="35"', home.text)

        # GA4 injection only when valid GA_MEASUREMENT_ID is set
        self.assertNotIn("googletagmanager.com/gtag/js", home.text)
        os.environ["GA_MEASUREMENT_ID"] = "G-TEST123456"
        self.news_api._HTML_PAGE_CACHE.clear()
        try:
            ga_res = self.news_client.get("/arcs", headers={"Host": "localhost:8000"})
            self.assertIn("https://www.googletagmanager.com/gtag/js?id=G-TEST123456", ga_res.text)
        finally:
            os.environ.pop("GA_MEASUREMENT_ID", None)
            self.news_api._HTML_PAGE_CACHE.clear()
        os.environ["GA_MEASUREMENT_ID"] = "<script>alert(1)</script>"
        try:
            bad_ga = self.news_client.get("/radar", headers={"Host": "localhost:8000"})
            self.assertNotIn("googletagmanager.com/gtag/js", bad_ga.text)
        finally:
            os.environ.pop("GA_MEASUREMENT_ID", None)

    def test_host_canonicalization_noindex_and_cache_isolation(self):
        base = "https://extrovertnerd.ravichauhanbhai26.workers.dev"
        hf_headers = {"Host": "ravi486chauhan-new-gen-data.hf.space"}
        canon_headers = {"Host": "extrovertnerd.ravichauhanbhai26.workers.dev"}

        for path in ("/", "/intel", f"/story/{self.story_id}"):
            hf_res = self.news_client.get(path, headers=hf_headers)
            self.assertEqual(hf_res.status_code, 200)
            self.assertIn('<meta name="robots" content="noindex, follow">', hf_res.text)
            self._assert_meta_description_and_canonical(hf_res.text, f"{base}{path}")

        vercel_res = self.news_client.get("/", headers={"Host": "preview-123.vercel.app"})
        self.assertEqual(vercel_res.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex, follow">', vercel_res.text)

        # Verify localhost is NOT marked noindex
        local_res = self.news_client.get("/", headers={"Host": "localhost:8000"})
        self.assertEqual(local_res.status_code, 200)
        self.assertNotIn('<meta name="robots" content="noindex, follow">', local_res.text)

        # Verify cache isolation: subsequent canonical workers.dev request must NOT get noindex
        home_clean = self.news_client.get("/", headers=canon_headers)
        self.assertEqual(home_clean.status_code, 200)
        self.assertNotIn('<meta name="robots" content="noindex, follow">', home_clean.text)
        intel_clean = self.news_client.get("/intel", headers=canon_headers)
        self.assertEqual(intel_clean.status_code, 200)
        self.assertNotIn('<meta name="robots" content="noindex, follow">', intel_clean.text)

        # Verify Cloudflare Worker custom header overcomes HF reverse-proxy Host overwrite
        cf_headers = {
            "Host": "ravi486chauhan-new-gen-data.hf.space",
            "X-Forwarded-Host": "ravi486chauhan-new-gen-data.hf.space",
            "X-ExtrovertNerd-Host": "extrovertnerd.ravichauhanbhai26.workers.dev",
        }
        cf_res = self.news_client.get("/", headers=cf_headers)
        self.assertEqual(cf_res.status_code, 200)
        self.assertNotIn('<meta name="robots" content="noindex, follow">', cf_res.text)

        cf_ledger_res = self.ledger_client.get("/entity/openai", headers={**cf_headers, "X-Forwarded-Prefix": "/ledger"})
        self.assertEqual(cf_ledger_res.status_code, 200)
        self.assertNotIn('<meta name="robots" content="noindex, follow">', cf_ledger_res.text)

        # When CLOUDFLARE_PROXY_SECRET is set, spoofed X-ExtrovertNerd-Host without secret MUST get noindex
        os.environ["CLOUDFLARE_PROXY_SECRET"] = "cf_secret_test_value"
        try:
            spoof = self.news_client.get(f"/story/{self.story_id}", headers=cf_headers)
            self.assertEqual(spoof.status_code, 200)
            self.assertIn('<meta name="robots" content="noindex, follow">', spoof.text)

            authed = self.news_client.get(
                f"/story/{self.story_id}",
                headers={**cf_headers, "X-ExtrovertNerd-Proxy-Secret": "cf_secret_test_value"},
            )
            self.assertEqual(authed.status_code, 200)
            self.assertNotIn('<meta name="robots" content="noindex, follow">', authed.text)
        finally:
            os.environ.pop("CLOUDFLARE_PROXY_SECRET", None)

    def test_ledger_pages_metadata_canonical_embed_and_claim_review(self):
        base = "https://extrovertnerd.ravichauhanbhai26.workers.dev"
        canon_headers = {
            "Host": "extrovertnerd.ravichauhanbhai26.workers.dev",
            "X-Forwarded-Prefix": "/ledger",
        }

        cases = [
            ("/?country=USA", f"{base}/ledger"),
            ("/country/us", f"{base}/ledger/country/usa"),
            ("/sector/ai-labs", f"{base}/ledger/sector/ai-labs"),
            ("/compare?a=openai&b=anthropic", f"{base}/ledger/compare"),
            ("/compare/openai-vs-anthropic", f"{base}/ledger/compare/openai-vs-anthropic"),
            ("/insights?tab=top", f"{base}/ledger/insights"),
            ("/methodology", f"{base}/ledger/methodology"),
            ("/entity/openai?filter=all", f"{base}/ledger/entity/openai"),
            (f"/claim/{self.claim_id}?ref=share", f"{base}/ledger/claim/{self.claim_id}"),
        ]
        for req_path, expected_canon in cases:
            res = self.ledger_client.get(req_path, headers=canon_headers)
            self.assertEqual(res.status_code, 200, f"Failed {req_path}")
            self._assert_meta_description_and_canonical(res.text, expected_canon)
            self.assertNotIn('<meta name="robots" content="noindex, follow">', res.text)
            self.assertIn('property="og:image" content="https://', res.text)

        vs_res = self.ledger_client.get("/compare/openai-vs-anthropic", headers=canon_headers)
        self.assertIn("OpenAI vs Anthropic", vs_res.text)

        ent_res = self.ledger_client.get("/entity/openai", headers=canon_headers)
        self.assertIn("Did OpenAI Keep Its Promises?", ent_res.text)
        self.assertIn("Copy Embed Code", ent_res.text)
        self.assertIn('href="/entity/OpenAI"', ent_res.text)
        self.assertIn('target=\\"_blank\\" rel=\\"noopener\\"' if '\\"noopener\\"' in ent_res.text else 'target="_blank" rel="noopener"', ent_res.text)
        self.assertIn("/ledger/entity/openai", ent_res.text)
        self.assertIn("/ledger/badge/openai.svg", ent_res.text)

        claim_res = self.ledger_client.get(f"/claim/{self.claim_id}", headers=canon_headers)
        self.assertIn("Verdict: KEPT", claim_res.text)
        self.assertIn('property="og:title"', claim_res.text)
        self.assertIn('name="twitter:card"', claim_res.text)
        claim_ld = self._extract_json_ld(claim_res.text)
        cr = next((d for d in claim_ld if d.get("@type") == "ClaimReview"), None)
        self.assertIsNotNone(cr, "Missing ClaimReview JSON-LD")
        self.assertEqual(cr.get("author", {}).get("name"), "ExtrovertNerd")
        self.assertEqual(cr.get("itemReviewed", {}).get("name"), "OpenAI")
        self.assertEqual(cr.get("reviewRating", {}).get("alternateName"), "Kept")

        # Host noindex check on Ledger
        hf_ledger = self.ledger_client.get(
            f"/claim/{self.claim_id}",
            headers={"Host": "ravi486chauhan-new-gen-data.hf.space", "X-Forwarded-Prefix": "/ledger"},
        )
        self.assertEqual(hf_ledger.status_code, 200)
        self.assertIn('<meta name="robots" content="noindex, follow">', hf_ledger.text)
        self._assert_meta_description_and_canonical(hf_ledger.text, f"{base}/ledger/claim/{self.claim_id}")

    def test_ledger_bridge_preserves_x_forwarded_host(self):
        import ledger_bridge
        import inspect
        src = inspect.getsource(ledger_bridge._sync_forward)
        self.assertIn("X-Forwarded-Host", src)
        self.assertIn("_BRIDGE_SESSION", src)

    def test_speed_optimizations_css_headers_etag_and_cache(self):
        news_dir = os.path.dirname(os.path.abspath(__file__))
        ledger_dir = os.path.abspath(os.path.join(news_dir, "..", "Tech_Promise_Ledger"))

        with open(os.path.join(news_dir, "static", "terminal.css"), "r", encoding="utf-8") as fh:
            t_css = fh.read()
        with open(os.path.join(ledger_dir, "static", "style.css"), "r", encoding="utf-8") as fh:
            l_css = fh.read()
        self.assertNotIn("@import url(", t_css[:300])
        self.assertNotIn("@import url(", l_css[:300])

        canon_headers = {"Host": "extrovertnerd.ravichauhanbhai26.workers.dev"}
        home_r = self.news_client.get("/", headers=canon_headers)
        self.assertEqual(home_r.status_code, 200)
        self.assertIn('rel="preconnect" href="https://fonts.googleapis.com"', home_r.text)
        etag = home_r.headers.get("etag")
        self.assertTrue(etag)
        self.assertIn("public", home_r.headers.get("cache-control", ""))

        r_304 = self.news_client.get("/", headers={**canon_headers, "If-None-Match": etag})
        self.assertEqual(r_304.status_code, 304)

        sm_r = self.news_client.get("/sitemap.xml", headers=canon_headers)
        self.assertEqual(sm_r.status_code, 200)
        sm_etag = sm_r.headers.get("etag")
        self.assertTrue(sm_etag)
        self.assertIn("max-age=300", sm_r.headers.get("cache-control", ""))
        self.assertEqual(
            self.news_client.get("/sitemap.xml", headers={**canon_headers, "If-None-Match": sm_etag}).status_code,
            304,
        )

        # Ledger ETag 304 & Cache-Control on entity / compare pages
        l_headers = {"Host": "extrovertnerd.ravichauhanbhai26.workers.dev", "X-Forwarded-Prefix": "/ledger"}
        l_ent = self.ledger_client.get("/entity/openai", headers=l_headers)
        self.assertEqual(l_ent.status_code, 200)
        l_etag = l_ent.headers.get("etag")
        self.assertTrue(l_etag)
        self.assertIn("public", l_ent.headers.get("cache-control", ""))
        self.assertEqual(
            self.ledger_client.get("/entity/openai", headers={**l_headers, "If-None-Match": l_etag}).status_code,
            304,
        )

        # Direct static asset serving on /ledger/static/style.css + traversal rejection
        css_r = self.news_client.get("/ledger/static/style.css")
        self.assertEqual(css_r.status_code, 200)
        self.assertIn("max-age=86400", css_r.headers.get("cache-control", ""))
        self.assertIn("--paper", css_r.text)

        # Public feed endpoint works cleanly with cache
        pf1 = self.news_client.get("/api/v1/public/feed?sector=all&limit=5")
        self.assertEqual(pf1.status_code, 200)
        self.assertGreaterEqual(pf1.json().get("count", 0), 1)

    def test_zero_emojis_in_templates(self):
        news_dir = os.path.dirname(os.path.abspath(__file__))
        ledger_dir = os.path.abspath(os.path.join(news_dir, "..", "Tech_Promise_Ledger"))
        strict_emoji_re = re.compile(r'[\U00010000-\U0010ffff]|[\u2600-\u27bf]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
        ledger_emoji_re = re.compile(r'[\U00010000-\U0010ffff]|[\u2300-\u23ff]|[\u2b50-\u2b55]')
        for fname in os.listdir(os.path.join(news_dir, "templates")):
            if not fname.endswith(".html"):
                continue
            with open(os.path.join(news_dir, "templates", fname), "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIsNone(strict_emoji_re.search(content), f"Emoji found in News_gen_new/templates/{fname}")
        for fname in os.listdir(os.path.join(ledger_dir, "templates")):
            if not fname.endswith(".html"):
                continue
            with open(os.path.join(ledger_dir, "templates", fname), "r", encoding="utf-8") as fh:
                content = fh.read()
            self.assertIsNone(ledger_emoji_re.search(content), f"Emoji found in Tech_Promise_Ledger/templates/{fname}")


if __name__ == "__main__":
    unittest.main()
