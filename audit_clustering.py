import time
from collectors import collect_all_sources
from intelligence import cluster_and_enrich_stories

print("=" * 70)
print("🔍 RUNNING LIVE MULTI-SOURCE CLUSTERING & DEDUPLICATION AUDIT")
print("=" * 70)

t0 = time.time()
raw_stories = collect_all_sources("ALL")
harvest_time = time.time() - t0
print(f"\n[+] Raw stories ingested: {len(raw_stories)} in {harvest_time:.2f}s")

t1 = time.time()
clustered = cluster_and_enrich_stories(raw_stories)
cluster_time = time.time() - t1
print(f"[+] Clustered into: {len(clustered)} unique canonical stories in {cluster_time:.2f}s")
print(f"[+] Duplication eliminated: {len(raw_stories) - len(clustered)} redundant articles ({(len(raw_stories) - len(clustered))/len(raw_stories)*100:.1f}%)")

print("\n" + "=" * 70)
print("📌 MULTI-SOURCE CONSOLIDATION EXAMPLES (Same story covered by multiple outlets):")
print("=" * 70)

multi_source_clusters = [s for s in clustered if s.get("source_count", 1) > 1]
print(f"Found {len(multi_source_clusters)} multi-source breakout events:")

for idx, s in enumerate(multi_source_clusters[:10], start=1):
    print(f"\n--- Cluster #{idx} (Score: {s.get('virality_score')}/100 | Sources: {s.get('source_count')}) ---")
    print(f"👑 MASTER HEADLINE: {s.get('title')}")
    print(f"📢 COVERED BY     : {s.get('covered_by')}")
    print(f"🏷️ METADATA       : Entity: {s.get('primary_entity')} | Event: {s.get('event_type')} | Urgency: {s.get('urgency')}")
    if s.get("key_people"):
        print(f"👤 KEY PEOPLE     : {', '.join(s.get('key_people'))}")
    print(f"⚡ TECH TAGS      : {', '.join(s.get('tech_tags', []))}")
    print(f"🖼️ VISUAL ASSET   : {'Real Photo' if 'procedural_' not in str(s.get('image_path')) else 'Procedural'}")
    
    devs = s.get("key_developments", [])
    if devs:
        print(f"📑 FUSED DEVELOPMENTS ({len(devs)} facts from reporting outlets):")
        for d in devs[:3]:
            print(f"   • {d}")

    imp = s.get("executive_impact", {})
    if imp:
        print("💡 3-WAY EXECUTIVE IMPACT:")
        print(f"   💼 Investor : {imp.get('business_investor')}")
        print(f"   🛠️ Developer: {imp.get('developer_engineer')}")
        print(f"   🛡️ Security : {imp.get('security_ciso')}")

print("\n" + "=" * 70)
print("🏆 TOP 5 OVERALL RANKED STORIES AFTER INTELLIGENCE ENRICHMENT:")
print("=" * 70)
for idx, s in enumerate(clustered[:5], start=1):
    print(f"{idx}. [{s.get('category')} | {s.get('event_type')}] {s.get('title')}")
    print(f"   Score: {s.get('virality_score')} | Covered by: {s.get('covered_by')} | Urgency: {s.get('urgency')}")
    print(f"   Entity: {s.get('primary_entity')} | Tags: {', '.join(s.get('tech_tags', []))}")
    print(f"   Takeaway: {s.get('why_it_matters')}\n")
