import os
import re
import html
from typing import List, Dict, Any, Tuple, Set
from classifier import verify_and_tag
from scorer import calculate_virality_score
from trend_engine import get_live_search_keywords

# ============================================================
#  ENTITY ALIAS & TAXONOMY DICTIONARIES
# ============================================================
ENTITY_ALIASES = {
    "nvidia": ["nvidia", "jensen huang", "blackwell", "geforce", "cuda", "h100", "b200"],
    "google": ["google", "alphabet", "deepmind", "gemini", "sundar pichai", "waymo"],
    "openai": ["openai", "chatgpt", "sam altman", "sora", "gpt-4", "gpt-5", "o1", "o3"],
    "apple": ["apple", "tim cook", "iphone", "ipad", "macbook", "ios", "macos"],
    "microsoft": ["microsoft", "satya nadella", "azure", "copilot", "windows"],
    "meta": ["meta", "mark zuckerberg", "facebook", "instagram", "llama", "threads"],
    "amazon": ["amazon", "aws", "andy jassy", "bezos"],
    "deepseek": ["deepseek", "liang wenfeng"],
    "anthropic": ["anthropic", "claude", "dario amodei"],
    "tsmc": ["tsmc", "taiwan semiconductor"],
    "spacex": ["spacex", "elon musk", "starship", "falcon"],
    "isro": ["isro", "chandrayaan", "gaganyaan"],
    "nasa": ["nasa", "james webb", "jwst", "artemis"],
    "linux": ["linux", "linus torvalds", "kernel", "ubuntu"]
}

KEY_PEOPLE = {
    "Jensen Huang": ["jensen huang", "jensen"],
    "Sam Altman": ["sam altman", "altman"],
    "Elon Musk": ["elon musk", "musk"],
    "Satya Nadella": ["satya nadella", "nadella"],
    "Sundar Pichai": ["sundar pichai", "pichai"],
    "Mark Zuckerberg": ["mark zuckerberg", "zuckerberg", "zuck"],
    "Tim Cook": ["tim cook"],
    "Dario Amodei": ["dario amodei", "amodei"],
    "Demis Hassabis": ["demis hassabis", "hassabis"],
    "Liang Wenfeng": ["liang wenfeng"],
    "Linus Torvalds": ["linus torvalds", "torvalds"],
    "Donald Trump": ["donald trump", "trump"],
    "Joe Biden": ["joe biden", "biden"]
}

KEY_ORGANIZATIONS = {
    "Nvidia": ["nvidia", "blackwell", "geforce", "cuda", "h100", "b200"],
    "OpenAI": ["openai", "chatgpt", "sora", "gpt-4", "gpt-5", "gpt4", "gpt5", "o1", "o3"],
    "Google": ["google", "alphabet", "deepmind", "gemini", "waymo"],
    "Apple": ["apple", "iphone", "ipad", "macbook", "ios", "macos"],
    "Microsoft": ["microsoft", "azure", "copilot", "windows"],
    "Meta": ["meta", "facebook", "instagram", "llama", "threads"],
    "Amazon": ["amazon", "aws", "bedrock"],
    "Anthropic": ["anthropic", "claude"],
    "DeepSeek": ["deepseek"],
    "TSMC": ["tsmc", "taiwan semiconductor"],
    "SpaceX": ["spacex", "starship", "falcon"],
    "Tesla": ["tesla", "cybertruck", "autopilot", "fsd"],
    "NASA": ["nasa", "artemis", "jwst", "james webb"],
    "CISA": ["cisa", "us-cert"],
    "CrowdStrike": ["crowdstrike", "falcon sensor"],
    "Cloudflare": ["cloudflare"],
    "Intel": ["intel", "gaudi"],
    "AMD": ["amd", "radeon", "instinct", "epyc"],
    "Hugging Face": ["hugging face", "huggingface"]
}

TECH_TAGS = {
    "LLM & Generative AI": ["llm", "foundation model", "generative ai", "diffusion", "transformer", "prompt", "weights", "moe", "fine-tuning"],
    "AI Agents & Automation": ["agent", "agents", "autonomous", "reasoning", "chain of thought", "tool use", "claude code"],
    "Semiconductors & Silicon": ["semiconductor", "chip", "gpu", "silicon", "foundry", "wafer", "packaging", "blackwell", "cuda", "qubit"],
    "Cybersecurity & CVE": ["zero-day", "cve", "vulnerability", "ransomware", "malware", "exploit", "breach", "phishing", "backdoor", "ddos", "spyware"],
    "Cloud & Distributed Systems": ["kubernetes", "docker", "serverless", "aws", "azure", "gcp", "datacenter", "database", "postgres", "linux", "kernel"],
    "Quantum Computing": ["quantum", "qubits", "superconducting", "gate fidelity", "quantum supremacy"],
    "Autonomous & Robotics": ["robot", "robotics", "humanoid", "autonomous driving", "self-driving", "waymo", "fsd"],
    "Space & DeepTech": ["orbit", "orbital", "satellite", "starship", "rocket", "lunar", "moon", "mars", "telescope", "astronomy"],
    "CleanTech & Mobility": ["ev", "electric vehicle", "battery", "cleantech", "solar", "grid", "energy storage", "lithium"],
    "Gaming & Engines": ["gta", "gameplay", "ps5", "xbox", "nintendo", "steam", "unreal engine", "cd projekt"]
}

EVENT_ACTIONS = {
    "LAUNCH_RELEASE": [
        "launch", "launches", "unveils", "releases", "announces", "debuts",
        "introduces", "reveals", "rolls out", "unveil", "release"
    ],
    "LEGAL_ANTITRUST": [
        "antitrust", "lawsuit", "sues", "judge", "court", "penalty", "fine",
        "ruling", "bans", "illegal", "monopoly", "regulator", "investigation", "pardon"
    ],
    "SECURITY_BREACH": [
        "hack", "hacked", "breach", "vulnerability", "zero-day", "cve",
        "exploit", "ransomware", "malware", "leak", "compromised", "patch", "cyberattack"
    ],
    "FUNDING_MNA": [
        "funding", "raises", "series a", "series b", "series c", "valuation",
        "acquired", "acquisition", "merger", "billion", "million", "invests", "ipo"
    ],
    "RESEARCH_BENCHMARK": [
        "benchmark", "paper", "accuracy", "fidelity", "breakthrough",
        "quantum", "algorithm", "qubit", "outperforms", "physics", "preprint", "arxiv"
    ],
    "CONTROVERSY_DEEPFAKE": [
        "deepfake", "scandal", "backlash", "criticism", "fake", "slop",
        "misuse", "dragged", "warns", "controversy"
    ]
}

ROUNDUP_PATTERNS = [
    r"\btoday in tech\b",
    r"\btech news roundup\b",
    r"\bmorning briefing\b",
    r"\bweekly recap\b",
    r"\btop \d+ stories\b",
    r"\bnews highlights\b",
    r"\bdaily digest\b"
]


def is_roundup_article(title: str) -> bool:
    """Detects multi-story link dumps and generic roundups."""
    t_lower = (title or "").lower()
    return any(re.search(pat, t_lower) for pat in ROUNDUP_PATTERNS)


def extract_entities(text: str) -> Set[str]:
    """Identifies major tech entities and companies present in text."""
    t_lower = text.lower()
    found = set()
    for canonical_name, aliases in ENTITY_ALIASES.items():
        if any(re.search(r'\b' + re.escape(alias) + r'\b', t_lower) for alias in aliases):
            found.add(canonical_name)
    return found


def extract_event_actions(text: str) -> Set[str]:
    """Identifies the underlying event or action type (e.g. Legal, Launch, Breach)."""
    t_lower = text.lower()
    found = set()
    for action_type, keywords in EVENT_ACTIONS.items():
        if any(re.search(r'\b' + re.escape(kw) + r'\b', t_lower) for kw in keywords):
            found.add(action_type)
    return found


def get_token_set(text: str) -> Set[str]:
    if not text or not isinstance(text, str):
        return set()
    stopwords = {
        "with", "that", "this", "from", "have", "more", "their", "about", "which",
        "after", "into", "over", "these", "could", "would", "first", "than", "been",
        "when", "where", "there", "what", "will", "latest", "just", "being", "warns",
        "using", "month", "next", "shows", "news", "today", "report", "tech", "video",
        "your", "even", "best", "make", "ways", "reveal", "tips", "tell", "tells",
        "says", "said", "like", "look", "here", "only", "also", "much", "many",
        "some", "such", "very", "well", "good", "great", "find", "back", "down",
        "take", "takes", "come", "comes", "want", "need", "know", "knows", "still",
        "think", "thinks", "going", "dont", "does", "cant", "wont", "another",
        "thing", "things", "people", "start", "starts", "again", "while", "during"
    }
    words = re.sub(r"[^\w\s]", "", text.lower()).split()
    return {w for w in words if len(w) > 3 and w not in stopwords}


def calculate_jaccard_similarity(set_a: set, set_b: set) -> float:
    """Computes true Jaccard similarity: |A ∩ B| / |A ∪ B|."""
    if not set_a or not set_b:
        return 0.0
    intersection = len(set_a.intersection(set_b))
    union = len(set_a.union(set_b))
    if union == 0 or intersection == 0:
        return 0.0
    return intersection / float(union)


def calculate_story_similarity(story_a: Dict[str, Any], story_b: Dict[str, Any]) -> float:
    """
    Computes a hybrid multi-source similarity score with strict guardrails:
    - Minimum 2 shared content tokens required.
    - True Jaccard token overlap.
    - Entity + Action type match with minimum token overlap.
    """
    title_a = story_a.get("title", "")
    title_b = story_b.get("title", "")

    tokens_a = get_token_set(title_a)
    tokens_b = get_token_set(title_b)
    shared_tokens = tokens_a.intersection(tokens_b)

    # Optional Semantic Similarity (fastembed BGE-small)
    sem_sim = 0.0
    vec_a = story_a.get("_semantic_vec")
    vec_b = story_b.get("_semantic_vec")
    if vec_a is not None and vec_b is not None:
        try:
            from semantic_engine import cosine_similarity
            sem_sim = cosine_similarity(vec_a, vec_b)
        except Exception:
            sem_sim = 0.0

    # High semantic similarity catches differently worded coverage of the same event
    if sem_sim >= 0.80:
        return min(0.99, 0.72 + (sem_sim - 0.80) * 1.2)

    entities_a = extract_entities(title_a)
    entities_b = extract_entities(title_b)
    shared_entities = entities_a.intersection(entities_b) if (entities_a and entities_b) else set()
    has_entity_match = len(shared_entities) > 0

    if has_entity_match and sem_sim >= 0.68:
        return min(0.95, 0.64 + (sem_sim - 0.68) * 1.0)

    # Hard Guardrail 1: Cannot be the same breaking news event if fewer than 2 content words match
    if len(shared_tokens) < 2:
        return 0.0

    token_sim = calculate_jaccard_similarity(tokens_a, tokens_b)

    # Rule 1: High true token similarity (>= 0.35 true Jaccard) is a direct event match
    if token_sim >= 0.35:
        return 0.70 + (token_sim * 0.25)

    actions_a = extract_event_actions(title_a)
    actions_b = extract_event_actions(title_b)
    shared_actions = actions_a.intersection(actions_b) if (actions_a and actions_b) else set()
    has_action_match = len(shared_actions) > 0

    # Rule 2: Shared Entity + Shared Action + at least 2 shared content tokens
    if has_entity_match and has_action_match and token_sim >= 0.18:
        return 0.65 + (token_sim * 0.25)

    # Rule 3: Shared Entity + at least 2 shared content tokens with token_sim >= 0.22
    if has_entity_match and token_sim >= 0.22:
        return 0.55 + (token_sim * 0.25)

    # Fallback weighted blend (only evaluated if len(shared_tokens) >= 2)
    score = (token_sim * 0.5) + (0.3 if has_entity_match else 0.0) + (0.2 if has_action_match else 0.0)
    return score


def rate_story_quality(story: Dict[str, Any]) -> int:
    """Rates candidate story quality to select the optimal canonical Master Card."""
    score = 0
    img = story.get("image_path")
    # Verified real photo heavily prioritized over procedural backdrop
    if img and os.path.exists(img):
        if "procedural_" not in os.path.basename(img):
            score += 35
        else:
            score += 10

    # Headline clarity (optimal length: 45 to 85 chars, no clickbait question marks)
    title = story.get("title", "")
    t_len = len(title)
    if 45 <= t_len <= 85:
        score += 15
    elif 30 <= t_len <= 110:
        score += 8

    if not title.endswith("?"):
        score += 5

    # Summary depth
    summary = story.get("summary", "")
    if len(summary.split()) >= 20:
        score += 15

    # Source credibility weight
    src = (story.get("source") or "").lower()
    if any(t1 in src for t1 in ["mit", "nature", "reuters", "verge", "arxiv", "cisa", "techcrunch", "ars technica"]):
        score += 10

    return score


def matches_any_topic(words: Set[str], text_lower: str, terms: List[str]) -> bool:
    """Matches keywords using strict word boundaries to avoid substring false positives (e.g. 'intel' in 'intelligence')."""
    for t in terms:
        if " " in t or "-" in t:
            if re.search(r'\b' + re.escape(t) + r'\b', text_lower):
                return True
        else:
            if t in words:
                return True
    return False


def generate_why_it_matters(story: Dict[str, Any]) -> str:
    """Contextually synthesizes business, developer, or security impact with strict word boundaries."""
    if story.get("why_it_matters") and len(story["why_it_matters"]) > 25:
        return story["why_it_matters"]

    title = story.get("title", "").lower()
    summary = story.get("summary", "").lower()
    combined = title + " " + summary
    words = set(re.findall(r'\b[a-z0-9\-]+\b', combined))

    # 1. Cybersecurity & Exploits (Checked first to catch all cyber incidents)
    if matches_any_topic(words, combined, [
        "zero-day", "cve", "ransomware", "breach", "malware", "vulnerability",
        "cyberattack", "cyber incident", "exploit", "threat", "phishing",
        "backdoor", "ddos", "spyware", "cisa", "compromised", "infosec", "hacked", "hackers"
    ]):
        return "Critical enterprise security advisory requiring immediate patch verification and perimeter defense updates."

    # 2. AI Model Benchmarks & Research
    if matches_any_topic(words, combined, [
        "benchmark", "outperforms", "weights", "reasoning", "tokens", "moe", "deepseek",
        "llm", "agent", "agents", "diffusion", "neural", "transformer", "fine-tuning", "prompt", "openai", "anthropic", "gemini"
    ]):
        return "Shifts the open-weights frontier, directly compressing inference costs for AI developers and enterprises."

    # 3. AI Misuse, Copyright & Legal
    if matches_any_topic(words, combined, [
        "deepfake", "copyright", "antitrust", "lawsuit", "court", "bans", "slop", "pardon", "scandal", "investigation"
    ]):
        return "Amplifies regulatory compliance exposure and accelerates watermarking, legal oversight, and provenance enforcement."

    # 4. Silicon, Hardware & Packaging
    if matches_any_topic(words, combined, [
        "analog", "semiconductor", "foundry", "tsmc", "packaging", "qubits", "fidelity", "gpu", "chip", "silicon", "processor", "nvidia", "amd", "intel"
    ]):
        return "Strategic silicon breakthrough bypassing power and thermal bottlenecks in high-performance compute."

    # 5. Cloud Infrastructure & Enterprise Systems
    if matches_any_topic(words, combined, [
        "cloud", "kubernetes", "aws", "azure", "gcp", "datacenter", "database", "serverless", "devops", "distributed"
    ]):
        return "Directly challenges legacy hyperscaler pricing models with developer-first distributed architecture."

    # 6. Venture Capital & Funding
    if matches_any_topic(words, combined, [
        "funding", "series a", "series b", "seed", "million", "billion", "valuation", "invest", "acquired", "acquisition"
    ]):
        return "Signals strong institutional investor conviction in foundational infrastructure over wrapper apps."

    # 7. Space & Frontier Exploration
    if matches_any_topic(words, combined, [
        "nasa", "spacex", "orbit", "satellite", "starship", "cosmos", "lunar", "moon", "mars", "telescope", "astronomy"
    ]):
        return "Expands commercial launch cadence and orbital payload capabilities for deep space infrastructure."

    # 8. Gaming & Interactive Entertainment
    if matches_any_topic(words, combined, [
        "gta", "gameplay", "ps5", "xbox", "nintendo", "steam", "esports", "cd projekt", "rpg", "unreal engine", "gaming"
    ]):
        return "Major franchise milestone influencing consumer engagement, graphics rendering, and interactive media spend."

    # 9. CleanTech & Electric Mobility
    if matches_any_topic(words, combined, [
        "ev", "electric vehicle", "battery", "tesla", "cleantech", "solar", "grid", "lithium"
    ]):
        return "Advances high-efficiency electrification and accelerates energy transition across transport and grids."

    # Fallback
    cat = story.get("category", "Tech & Innovation")
    return f"Key structural shift in {cat} with long-term implications for product roadmaps and adoption."


def extract_deep_metadata(title: str, summary: str, source: str = "", score: int = 50) -> Dict[str, Any]:
    """Extracts structured entities, individuals, tech tags, event type, and urgency level."""
    text_lower = f"{title} {summary}".lower()
    words = set(re.findall(r'\b[a-z0-9\-]+\b', text_lower))

    # 1. Key Individuals
    people_found = []
    for person, aliases in KEY_PEOPLE.items():
        if any(re.search(r'\b' + re.escape(alias) + r'\b', text_lower) for alias in aliases):
            people_found.append(person)

    # 2. Key Organizations & Primary Entity
    orgs_found = []
    for org, aliases in KEY_ORGANIZATIONS.items():
        if any(re.search(r'\b' + re.escape(alias) + r'\b', text_lower) for alias in aliases):
            orgs_found.append(org)

    primary_entity = orgs_found[0] if orgs_found else "Technology Ecosystem"

    # 3. Granular Tech Tags
    matched_tags = []
    for tag, kws in TECH_TAGS.items():
        if matches_any_topic(words, text_lower, kws):
            matched_tags.append(tag)
    if not matched_tags:
        matched_tags.append("Software & Systems")

    # 4. Strict Event Type Classification
    if matches_any_topic(words, text_lower, [
        "cve", "zero-day", "breach", "ransomware", "malware", "vulnerability",
        "exploit", "cyberattack", "backdoor", "hacked", "cyber incident"
    ]):
        event_type = "SECURITY_INCIDENT"
    elif matches_any_topic(words, text_lower, [
        "antitrust", "lawsuit", "court", "judge", "ruling", "fine", "bans",
        "pardon", "monopoly", "regulator", "investigation"
    ]):
        event_type = "LEGAL_REGULATORY"
    elif matches_any_topic(words, text_lower, [
        "funding", "raises", "series a", "series b", "series c", "valuation",
        "acquired", "acquisition", "merger", "ipo"
    ]):
        event_type = "FUNDING_MNA"
    elif matches_any_topic(words, text_lower, [
        "outage", "ground stop", "downtime", "disruption", "blackout"
    ]):
        event_type = "INFRASTRUCTURE_OUTAGE"
    elif matches_any_topic(words, text_lower, [
        "paper", "arxiv", "benchmark", "preprint", "research", "accuracy", "fidelity", "qubit"
    ]):
        event_type = "RESEARCH_PREPRINT"
    elif matches_any_topic(words, text_lower, [
        "launch", "launches", "unveils", "releases", "debuts", "introduces", "announces", "rolls out"
    ]):
        event_type = "PRODUCT_LAUNCH"
    else:
        event_type = "INDUSTRY_ANALYSIS"

    # 5. Risk & Urgency Level
    if event_type in ("SECURITY_INCIDENT", "INFRASTRUCTURE_OUTAGE") or (score >= 80 and event_type == "LEGAL_REGULATORY"):
        urgency = "CRITICAL"
    elif score >= 65 or len(orgs_found) >= 2 or len(people_found) >= 2:
        urgency = "HIGH"
    elif score >= 50:
        urgency = "STANDARD"
    else:
        urgency = "LOW"

    return {
        "primary_entity": primary_entity,
        "organizations": orgs_found,
        "key_people": people_found,
        "tech_tags": matched_tags[:3],
        "event_type": event_type,
        "urgency": urgency
    }


def synthesize_three_way_impact(event_type: str, tech_tags: List[str], entity: str, title: str, summary: str) -> Dict[str, str]:
    """Contextually synthesizes Business, Developer, and Security perspectives."""
    tag_str = " ".join(tech_tags).lower()

    # 1. Business & Investor
    if event_type == "SECURITY_INCIDENT":
        biz = f"Elevates enterprise breach liability and vendor risk scrutiny around {entity}; potential near-term customer friction."
    elif event_type == "LEGAL_REGULATORY":
        biz = f"Signals aggressive antitrust and regulatory enforcement, reshaping competitive moats and platform governance for {entity}."
    elif event_type == "FUNDING_MNA":
        biz = f"Validates institutional investor conviction in foundational {entity} infrastructure amidst a flight to quality."
    elif "semiconductors" in tag_str:
        biz = f"Directly impacts compute capex and supply chain lead times for enterprise AI hyperscalers reliant on {entity}."
    else:
        biz = f"Accelerates market consolidation and expands total addressable market (TAM) for modern {entity} enterprise workflows."

    # 2. Engineering & Architecture
    if "llm" in tag_str or "reasoning" in tag_str:
        eng = "Compresses inference unit economics; developers can replace expensive commercial APIs with optimized local weights."
    elif event_type == "SECURITY_INCIDENT":
        eng = "Requires immediate dependency audits, credential rotation, and egress traffic inspection across vulnerable runtime environments."
    elif "cloud" in tag_str or event_type == "INFRASTRUCTURE_OUTAGE":
        eng = "Exposes single-point-of-failure vulnerabilities in hyperscaler dependencies, accelerating multi-cloud and failover architecture."
    elif "semiconductors" in tag_str:
        eng = "Bypasses thermal and memory bandwidth bottlenecks, unlocking faster kernel execution for high-throughput training."
    else:
        eng = f"Streamlines developer toolchains and reduces operational overhead across production {entity} deployments."

    # 3. Security & CISO Risk
    if event_type == "SECURITY_INCIDENT":
        sec = "Active exploit threat in the wild; perimeter defensive teams must apply emergency mitigations within 24 hours."
    elif "llm" in tag_str or "agents" in tag_str:
        sec = "Expands autonomous prompt injection and untrusted tool invocation attack surfaces across internal enterprise networks."
    elif event_type == "LEGAL_REGULATORY":
        sec = "Requires updated compliance documentation, audit trails, and strict data provenance tracking to avert regulatory fines."
    else:
        sec = "Standard risk posture; baseline identity verification and access controls remain sufficient."

    return {
        "business_investor": biz,
        "developer_engineer": eng,
        "security_ciso": sec
    }


def fuse_cluster_intelligence(members: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Synthesizes distinctive reporting angles from all cluster members into a unified fact dossier."""
    if not members:
        return {
            "fused_brief": "",
            "key_developments": [],
            "deep_metadata": {},
            "executive_impact": {}
        }

    extracted_facts = []
    seen_sentence_tokens = []

    for m in members:
        src = m.get("source", "Verified Source")
        text = f"{m.get('title', '')}. {m.get('summary', '')}"
        sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if len(s.strip()) >= 25]

        for sent in sentences[:2]:
            sent_tokens = get_token_set(sent)
            if len(sent_tokens) < 3:
                continue

            # Check similarity against previously extracted sentences to eliminate redundancy
            is_redundant = False
            for existing_tokens in seen_sentence_tokens:
                sim = calculate_jaccard_similarity(sent_tokens, existing_tokens)
                if sim >= 0.40:
                    is_redundant = True
                    break

            if not is_redundant:
                seen_sentence_tokens.append(sent_tokens)
                extracted_facts.append((src, sent))

    key_developments = []
    brief_sentences = []

    for src, fact in extracted_facts[:4]:
        clean_fact = " ".join(fact.split()[:40]).rstrip(".") + "."
        key_developments.append(f"[{src}] {clean_fact}")
        brief_sentences.append(clean_fact)

    from collectors import finalize_complete_summary
    fused_brief = finalize_complete_summary(" ".join(brief_sentences[:3]), max_words=55)

    head_member = members[0]
    deep_meta = extract_deep_metadata(
        head_member.get("title", ""),
        fused_brief or head_member.get("summary", ""),
        head_member.get("source", ""),
        head_member.get("virality_score", 50)
    )

    exec_impact = synthesize_three_way_impact(
        deep_meta["event_type"],
        deep_meta["tech_tags"],
        deep_meta["primary_entity"],
        head_member.get("title", ""),
        fused_brief
    )

    return {
        "fused_brief": fused_brief,
        "key_developments": key_developments,
        "deep_metadata": deep_meta,
        "executive_impact": exec_impact
    }


def cluster_and_enrich_stories(stories: List[Dict[str, Any]], trends=None) -> List[Dict[str, Any]]:
    """
    Advanced Multi-Source Clustering:
    1. Unescapes HTML entities across all incoming items.
    2. Groups multi-source reporting into canonical clusters via entity + action binding.
    3. Prevents centroid drift by pinning cluster comparison to the anchor story.
    4. Selects the highest-quality journalistic candidate (preferring real photos) as Master Story.
    5. Compiles all reporting sources into an authoritative credit line:
       'Covered by: TechCrunch • The Verge • Ars Technica'
    6. Multi-source virality boost (+25 pts for 4+ sources).
    """
    if not trends:
        trends = get_live_search_keywords()

    # 1. Clean HTML entities & filter out roundups
    clean_candidates = []
    for s in stories:
        if is_roundup_article(s.get("title", "")):
            continue
        s["title"] = html.unescape(s.get("title", "")).strip()
        s["summary"] = html.unescape(s.get("summary", "")).strip()
        clean_candidates.append(s)

    tagged = verify_and_tag(clean_candidates)
    scored = [calculate_virality_score(s, trends) for s in tagged]

    # Precompute batch semantic vectors for clustering (no-op if fastembed unavailable)
    try:
        from semantic_engine import embed_texts, get_story_text
        vecs = embed_texts([get_story_text(s) for s in scored])
        if vecs and len(vecs) == len(scored):
            for s, v in zip(scored, vecs):
                s["_semantic_vec"] = v
    except Exception:
        pass

    clusters = []

    for story in scored:
        matched_cluster = None
        best_sim = 0.0

        for cluster in clusters:
            # Compare against both anchor and head to prevent drift while allowing phrasing flexibility
            sim_anchor = calculate_story_similarity(story, cluster["anchor"])
            sim_head = calculate_story_similarity(story, cluster["head"])
            sim = max(sim_anchor, sim_head)

            if sim >= 0.45 and sim > best_sim:
                matched_cluster = cluster
                best_sim = sim

        if matched_cluster:
            matched_cluster["members"].append(story)
            matched_cluster["sources"].add(story.get("source", "Verified Source"))
            # Re-evaluate Master Story: choose the highest-rated candidate
            candidate_rating = rate_story_quality(story)
            if candidate_rating > matched_cluster["head_rating"]:
                matched_cluster["head"] = story
                matched_cluster["head_rating"] = candidate_rating
        else:
            clusters.append({
                "anchor": story,
                "head": story,
                "head_rating": rate_story_quality(story),
                "members": [story],
                "sources": {story.get("source", "Verified Source")}
            })

    # 2. Enrich Master Stories with combined sources and saturation boost
    canonical_stories = []
    for c in clusters:
        master = c["head"]
        all_sources = sorted(list(c["sources"]))
        source_count = len(all_sources)

        master["source_count"] = source_count
        master["multi_sources"] = all_sources
        master["cluster_size"] = len(c["members"])
        master["member_titles"] = [m.get("title") for m in c["members"]]

        # Construct elegant attribution line
        if source_count > 1:
            master["covered_by"] = " • ".join(all_sources[:4])
            if source_count > 4:
                master["covered_by"] += f" (+{source_count - 4} more)"
        else:
            master["covered_by"] = master.get("source", "Verified Source")

        # Multi-Source Fact Fusion & Deep Intelligence Extraction
        fusion = fuse_cluster_intelligence(c["members"])
        master["fused_brief"] = fusion["fused_brief"]
        master["key_developments"] = fusion["key_developments"]
        master["executive_impact"] = fusion["executive_impact"]
        master["deep_metadata"] = fusion["deep_metadata"]
        master["event_type"] = fusion["deep_metadata"]["event_type"]
        master["primary_entity"] = fusion["deep_metadata"]["primary_entity"]
        master["key_people"] = fusion["deep_metadata"]["key_people"]
        master["tech_tags"] = fusion["deep_metadata"]["tech_tags"]
        master["urgency"] = fusion["deep_metadata"]["urgency"]

        # If fusion created a deeper combined summary, set it as canonical summary
        if fusion["fused_brief"] and len(fusion["fused_brief"]) > len(master.get("summary", "")):
            master["summary"] = fusion["fused_brief"]

        # Multi-Source Saturation Virality Boost
        if source_count >= 4:
            master["virality_score"] = min(100, master.get("virality_score", 0) + 25)
        elif source_count == 3:
            master["virality_score"] = min(100, master.get("virality_score", 0) + 18)
        elif source_count == 2:
            master["virality_score"] = min(100, master.get("virality_score", 0) + 10)

        master["why_it_matters"] = generate_why_it_matters(master)
        canonical_stories.append(master)

    return sorted(canonical_stories, key=lambda x: x.get("virality_score", 0), reverse=True)


def has_valid_image(story: Dict[str, Any]) -> bool:
    img_path = story.get("image_path")
    if img_path and isinstance(img_path, str) and os.path.exists(img_path):
        try:
            return os.path.getsize(img_path) > 3000
        except OSError:
            return False
    return False


def is_fuzzy_duplicate(new_title: str, history_data: List[Any]) -> bool:
    new_tokens = get_token_set(str(new_title))
    if not new_tokens:
        return False

    for item in history_data:
        if isinstance(item, dict):
            past_title = item.get("title", "")
        elif isinstance(item, str):
            past_title = item
        else:
            continue

        past_tokens = get_token_set(past_title)
        intersection = new_tokens.intersection(past_tokens)
        if len(intersection) >= 3:
            similarity = len(intersection) / float(min(len(new_tokens), len(past_tokens)))
            if similarity > 0.45:
                return True
    return False


def assign_tiers(
    stories: List[Dict[str, Any]],
    history: List[Dict[str, Any]] = None,
    max_top_10: int = 10,
    max_newsletter: int = 35
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]:
    if history is None:
        history = []

    top_10 = []
    newsletter = []

    # 1. Select Top 10 with verified images and deduplication
    for s in stories:
        if is_fuzzy_duplicate(s.get("title", ""), history):
            continue
        if has_valid_image(s) and len(top_10) < max_top_10:
            s["tier"] = "TOP_10"
            top_10.append(s)

    # Fallback to fill top 10 if needed
    if len(top_10) < max_top_10:
        for s in stories:
            if s not in top_10 and not is_fuzzy_duplicate(s.get("title", ""), history):
                s["tier"] = "TOP_10"
                top_10.append(s)
                if len(top_10) == max_top_10:
                    break

    # 2. Select Newsletter items (curated across categories)
    for s in stories:
        if s in top_10:
            continue
        if len(newsletter) < max_newsletter and s.get("virality_score", 0) >= 30:
            s["tier"] = "TIER_2_NEWSLETTER"
            newsletter.append(s)
        else:
            s["tier"] = "ARCHIVE"

    return top_10, newsletter, stories
