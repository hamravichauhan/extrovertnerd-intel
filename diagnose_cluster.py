import sqlite3
import json
import html
from intelligence import calculate_story_similarity, extract_entities, extract_event_actions, get_token_set
from vault import get_db_connection

conn = get_db_connection()
cursor = conn.cursor()
cursor.execute("SELECT raw_json FROM stories ORDER BY harvested_at DESC LIMIT 300")
rows = cursor.fetchall()
conn.close()

raw_stories = []
for r in rows:
    if r["raw_json"]:
        s = json.loads(r["raw_json"])
        s["title"] = html.unescape(s.get("title", ""))
        raw_stories.append(s)

print(f"Loaded {len(raw_stories)} stories from vault.")

# Manual cluster tracking
clusters = []
for story in raw_stories:
    matched = None
    best_sim = 0.0
    for c in clusters:
        # compare with cluster head
        sim = calculate_story_similarity(story, c["head"])
        if sim >= 0.45 and sim > best_sim:
            matched = c
            best_sim = sim
    
    if matched:
        matched["members"].append(story)
        matched["sources"].add(story.get("source", "Verified"))
    else:
        clusters.append({
            "head": story,
            "members": [story],
            "sources": {story.get("source", "Verified")}
        })

multi = [c for c in clusters if len(c["members"]) > 1]
print(f"Total clusters: {len(clusters)} | Multi-article clusters: {len(multi)}")

for idx, c in enumerate(multi, 1):
    print(f"\n=======================================================")
    print(f"CLUSTER #{idx} (Size: {len(c['members'])}, Sources: {len(c['sources'])})")
    print(f"HEAD: {c['head'].get('title')} [{c['head'].get('source')}]")
    print(f"SOURCES: {sorted(list(c['sources']))}")
    print(f"MEMBERS:")
    for m in c["members"]:
        print(f"   * {m.get('title')} [{m.get('source')}]")
