import time
from collectors import collect_all_sources
from intelligence import cluster_and_enrich_stories
from timeline import link_chronological_story_arcs
from vault import list_recent_arcs

print("=" * 70)
print("🔍 AUDITING TEMPORAL STORY ARCS & CHRONOLOGICAL LINKING")
print("=" * 70)

t0 = time.time()
raw = collect_all_sources("ALL")
t_harvest = time.time() - t0
print(f"\n[+] Raw stories harvested: {len(raw)} in {t_harvest:.2f}s")

t1 = time.time()
clustered = cluster_and_enrich_stories(raw)
t_cluster = time.time() - t1
print(f"[+] Clustered into: {len(clustered)} unique canonical stories in {t_cluster:.2f}s")

t2 = time.time()
linked = link_chronological_story_arcs(clustered)
t_link = time.time() - t2
print(f"[+] Story Arc Linking completed in {t_link:.2f}s")

active_arcs = [s for s in linked if s.get("arc_timeline") and len(s["arc_timeline"]) > 1]
print(f"\n[+] Detected {len(active_arcs)} stories connected to evolving multi-chapter Story Arcs!")

for idx, s in enumerate(active_arcs[:5], start=1):
    print("\n" + "=" * 70)
    print(f"⏳ STORY ARC #{idx}: {s.get('arc_title')}")
    print(f"👑 LATEST HEADLINE : {s.get('title')}")
    print(f"🏷️ PRIMARY ENTITY  : {s.get('primary_entity')} | EVENT: {s.get('event_type')}")
    if s.get("key_people"):
        print(f"👤 KEY PEOPLE      : {', '.join(s.get('key_people'))}")
    print(f"⚡ TECH TAGS       : {', '.join(s.get('tech_tags', []))}")
    print("📜 CHRONOLOGICAL TIMELINE (Milestones):")
    for ch in s.get("arc_timeline", []):
        print(f"   Chapter {ch['chapter']} [{ch['date']} | {ch['source']}]: {ch['title']}")

print("\n" + "=" * 70)
print(f"🏛️ TOTAL REGISTERED STORY ARCS IN DATABASE: {len(list_recent_arcs(limit=50))}")
print("=" * 70)
