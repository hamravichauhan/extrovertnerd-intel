import json
import os
import shutil
import tempfile
import time

_TMP_API_DIR = tempfile.mkdtemp(prefix="en_test_api_")
os.environ.setdefault("EXTROVERTNERD_DATA_DIR", _TMP_API_DIR)
os.environ.setdefault("LOCAL_TEST_MODE", "true")

from fastapi.testclient import TestClient
from api import app
from auth_manager import generate_new_api_key
from vault import get_db_connection, init_vault

client = TestClient(app)

KEY_FREE = ""
KEY_PRO = ""
KEY_ENTERPRISE = ""
KEY_ADMIN = ""


def run_api_audit_and_tests():
    global KEY_FREE, KEY_PRO, KEY_ENTERPRISE, KEY_ADMIN
    init_vault()
    conn = get_db_connection()
    if conn.execute("SELECT COUNT(*) FROM stories").fetchone()[0] == 0:
        conn.execute(
            """
            INSERT INTO stories (id, title, summary, link, source, category, virality_score, harvested_at, tier, why_it_matters, metrics, key_quotes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "api_test_seed_1",
                "Nvidia Unveils Next-Gen AI Chip Cluster",
                "Nvidia details high-bandwidth interconnect and $10B capex partnership.",
                "https://example.com/nvidia-cluster",
                "Wire",
                "AI_RESEARCH",
                95,
                "2026-12-01T00:00:00Z",
                "TOP_10",
                "Sets new compute density baseline.",
                json.dumps(["$10B", "CVE-2026-0001"]),
                json.dumps(["Architecture drives performance."]),
            ),
        )
        conn.commit()
    conn.close()
    KEY_FREE = generate_new_api_key("free", "api_free@example.com")["api_key"]
    KEY_PRO = generate_new_api_key("pro", "api_pro@example.com")["api_key"]
    KEY_ENTERPRISE = generate_new_api_key("enterprise", "api_ent@example.com")["api_key"]
    KEY_ADMIN = generate_new_api_key("admin", "api_admin@example.com")["api_key"]

    print("=" * 75)
    print("🧪 1. SYSTEM HEALTH & PUBLIC ACCESS TESTS")
    print("=" * 75)

    # 1. Health Check
    t0 = time.time()
    res = client.get("/api/v1/health")
    latency = (time.time() - t0) * 1000
    assert res.status_code == 200, f"Health check failed: {res.text}"
    data = res.json()
    print(f"  ✅ Health Endpoint      : Status={data['status']} | Latency={latency:.1f}ms")
    assert data["database"]["status"] == "connected"

    # 2. Web Dashboard HTML
    t0 = time.time()
    res = client.get("/")
    latency = (time.time() - t0) * 1000
    assert res.status_code == 200, f"Dashboard failed: {res.text}"
    assert "Tech Intelligence" in res.text
    print(f"  ✅ Web Dashboard HTML   : Loaded {len(res.text)} bytes | Latency={latency:.1f}ms")

    print("\n" + "=" * 75)
    print("🧪 2. AUTHENTICATION & MULTI-TIER RATE LIMIT TESTS")
    print("=" * 75)

    # 3. Anonymous Public Access
    res = client.get("/api/v1/keys/verify")
    assert res.status_code == 200, f"Anonymous verify failed: {res.text}"
    data = res.json()
    print(f"  ✅ Anonymous Client     : Tier={data['tier']} | Limit={data['daily_limit']} req/day")

    # 4. Invalid API Key Rejection (401)
    res = client.get("/api/v1/keys/verify", headers={"X-API-Key": "agy_invalid_bogus_key"})
    assert res.status_code == 401, f"Expected 401, got {res.status_code}"
    print("  ✅ Invalid Key Test     : Correctly rejected with HTTP 401 Unauthorized")

    # 5. Free Developer Key
    res = client.get("/api/v1/keys/verify", headers={"X-API-Key": KEY_FREE})
    assert res.status_code == 200, f"Free key verify failed: {res.text}"
    data = res.json()
    assert data["tier"] == "free"
    print(f"  ✅ Free Developer Key   : Tier={data['tier']} | Limit={data['daily_limit']} req/day | Remaining={data['remaining_today']}")

    # 6. Pro Subscriber Key
    res = client.get("/api/v1/keys/verify", headers={"X-API-Key": KEY_PRO})
    assert res.status_code == 200, f"Pro key verify failed: {res.text}"
    data = res.json()
    assert data["tier"] == "pro"
    assert data["daily_limit"] == 10000
    print(f"  ✅ Pro Subscriber Key   : Tier={data['tier']} | Limit={data['daily_limit']} req/day ($49/mo Tier)")

    print("\n" + "=" * 75)
    print("🧪 3. CORE INTELLIGENCE & REFINED STORY ENDPOINTS")
    print("=" * 75)

    # 7. Top Ranked Stories (/api/v1/stories/top)
    t0 = time.time()
    res = client.get("/api/v1/stories/top?limit=5", headers={"X-API-Key": KEY_PRO})
    latency = (time.time() - t0) * 1000
    assert res.status_code == 200, f"Top stories failed: {res.text}"
    data = res.json()
    stories = data.get("stories", [])
    print(f"  ✅ Top Stories Feed     : Returned {len(stories)} stories | Latency={latency:.1f}ms")
    assert len(stories) > 0, "No stories returned in top feed"

    first = stories[0]
    print(f"     • Headline: {first.get('title')[:60]}...")
    print(f"     • Virality Score: {first.get('virality_score')}/100 | Source: {first.get('source')}")
    # Verify metrics and quotes are real Python lists (not stringified JSON)
    assert isinstance(first.get("metrics"), list), "Metrics must be parsed into list"
    assert isinstance(first.get("key_quotes"), list), "Key quotes must be parsed into list"
    print(f"     • Extracted Metrics: {first.get('metrics')}")
    print(f"     • Deserialization Check: Metrics and Quotes parsed cleanly into native JSON arrays.")

    # 8. Domain Radar (/api/v1/stories/radar)
    t0 = time.time()
    res = client.get("/api/v1/stories/radar?per_category=3", headers={"X-API-Key": KEY_PRO})
    latency = (time.time() - t0) * 1000
    assert res.status_code == 200, f"Radar failed: {res.text}"
    data = res.json()
    print(f"  ✅ Domain Radar         : Categories={data['categories_count']} | Latency={latency:.1f}ms")

    # 9. Search Endpoint (/api/v1/search)
    t0 = time.time()
    res = client.get("/api/v1/search?q=Nvidia&limit=5", headers={"X-API-Key": KEY_PRO})
    latency = (time.time() - t0) * 1000
    assert res.status_code == 200, f"Search failed: {res.text}"
    data = res.json()
    print(f"  ✅ Full-Text Search     : Query='Nvidia' | Matches={data['count']} | Latency={latency:.1f}ms")

    print("\n" + "=" * 75)
    print("🧪 4. TEMPORAL STORY ARCS & SAGAS")
    print("=" * 75)

    # 10. List Story Arcs (/api/v1/arcs)
    res = client.get("/api/v1/arcs?limit=5", headers={"X-API-Key": KEY_PRO})
    assert res.status_code == 200, f"Arcs failed: {res.text}"
    data = res.json()
    arcs = data.get("arcs", [])
    print(f"  ✅ Story Arcs List      : Active Developing Arcs={data['count']}")
    if arcs:
        first_arc = arcs[0]
        print(f"     • Arc Title: {first_arc['arc_title']} ({first_arc['chapter_count']} Chapters)")
        # 11. Single Arc Detail
        res_detail = client.get(f"/api/v1/arcs/{first_arc['arc_id']}", headers={"X-API-Key": KEY_PRO})
        assert res_detail.status_code == 200, f"Arc detail failed: {res_detail.text}"
        detail_data = res_detail.json()
        assert "timeline" in detail_data
        print(f"  ✅ Story Arc Detail     : Successfully fetched chronological timeline ({len(detail_data['timeline'])} milestones)")

    print("\n" + "=" * 75)
    print("🧪 5. INSTITUTIONAL METRICS FEEDS (VENTURE & SECURITY)")
    print("=" * 75)

    # 12. Venture Funding Deals Feed (/api/v1/metrics/funding)
    res = client.get("/api/v1/metrics/funding?limit=5", headers={"X-API-Key": KEY_PRO})
    assert res.status_code == 200, f"Funding feed failed: {res.text}"
    data = res.json()
    print(f"  ✅ Funding & M&A Feed   : Returned {data['count']} deals ($/€/£)")

    # 13. Cybersecurity & CVE Advisories Feed (/api/v1/metrics/security)
    res = client.get("/api/v1/metrics/security?limit=5", headers={"X-API-Key": KEY_PRO})
    assert res.status_code == 200, f"Security feed failed: {res.text}"
    data = res.json()
    print(f"  ✅ Cybersecurity Feed   : Returned {data['count']} CVE/CVSS advisories")

    # 14. Pre-Viral Velocity Radar (/api/v1/velocity)
    res = client.get("/api/v1/velocity?limit=5", headers={"X-API-Key": KEY_PRO})
    assert res.status_code == 200, f"Velocity failed: {res.text}"
    data = res.json()
    print(f"  ✅ Velocity Radar       : Accelerating Topics={len(data['accelerating_topics'])}")

    print("\n" + "=" * 75)
    print("🧪 6. AI AGENT TOOL CALLING (MCP SCHEMA) & ADMIN OPERATIONS")
    print("=" * 75)

    # 15. MCP Tool Calling Schema (/api/v1/mcp/tools)
    res = client.get("/api/v1/mcp/tools")
    assert res.status_code == 200, f"MCP schema failed: {res.text}"
    data = res.json()
    assert "tools" in data and len(data["tools"]) >= 4
    tool_names = [t["name"] for t in data["tools"]]
    print(f"  ✅ AI Agent MCP Schema  : Declared Tools={tool_names}")

    # 16. Admin Authorization Gate Check: Free Key Attempting Pipeline Trigger (403)
    res = client.post("/api/v1/pipeline/run", headers={"X-API-Key": KEY_FREE})
    assert res.status_code == 403, f"Expected 403 Forbidden, got {res.status_code}"
    print("  ✅ Admin Gate Test      : Free tier rejected from running pipeline (HTTP 403)")

    # 17. Commercial Key Generation (Admin Key)
    new_customer_key = None
    res = client.post("/api/v1/keys/generate?tier=pro&owner=hedgefund_alpha@nyc.com", headers={"X-API-Key": KEY_ADMIN})
    assert res.status_code == 200, f"Key generation failed: {res.text}"
    key_resp = res.json()
    new_customer_key = key_resp["api_key"]
    print(f"  ✅ Dynamic Key Creation : Generated new Pro Key: {new_customer_key[:16]}... for {key_resp['owner']}")

    # 18. Verify the newly generated key works immediately
    res = client.get("/api/v1/keys/verify", headers={"X-API-Key": new_customer_key})
    assert res.status_code == 200
    assert res.json()["tier"] == "pro"
    print("  ✅ Key Provision Check  : Newly generated key verified immediately with active quota")

    print("\n" + "=" * 75)
    print("🎉 ALL 18 ENTERPRISE API TEST SCENARIOS PASSED WITH 100% SUCCESS!")
    print("=" * 75)


if __name__ == "__main__":
    try:
        run_api_audit_and_tests()
    finally:
        shutil.rmtree(_TMP_API_DIR, ignore_errors=True)
