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
    print(f"💡 WHY IT MATTERS : {s.get('why_it_matters')}")
    print(f"🖼️ VISUAL ASSET   : {'Real Photo' if 'procedural_' not in str(s.get('image_path')) else 'Procedural'}")
    print(f"📑 CONSOLIDATED ARTICLES ({len(s.get('member_titles', []))} total):")
    for m in s.get('member_titles', [])[:4]:
        print(f"   • {m}")

print("\n" + "=" * 70)
print("🏆 TOP 5 OVERALL RANKED STORIES AFTER DEDUPLICATION:")
print("=" * 70)
for idx, s in enumerate(clustered[:5], start=1):
    print(f"{idx}. [{s.get('category')}] {s.get('title')}")
    print(f"   Score: {s.get('virality_score')} | Covered by: {s.get('covered_by')}")
    print(f"   Takeaway: {s.get('why_it_matters')}\n")
