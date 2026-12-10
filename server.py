#!/usr/bin/env python3
import html
import http.server
import json
import os
import re
import socketserver
import sqlite3
import threading
import time
import urllib.parse

import requests

try:
    from youtube_transcript_api import YouTubeTranscriptApi
except ImportError:
    YouTubeTranscriptApi = None

PORT = int(os.environ.get("PORT", 8000))

DB_FILE = "signs.db"
CACHE_DB_FILE = "gloss_cache.db"
API_KEY_FILE = "api_key.json"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
SIGNS_VOCAB = set()


def _read_api_key_config():
    cfg = {}
    try:
        if os.path.exists(API_KEY_FILE):
            with open(API_KEY_FILE, "r", encoding="utf-8") as f:
                parsed = json.load(f)
                if isinstance(parsed, dict):
                    cfg = parsed
    except Exception:
        cfg = {}
    return cfg


def _read_dotenv_key():
    try:
        if os.path.exists(".env"):
            with open(".env", "r", encoding="utf-8") as f:
                for line in f:
                    s = line.strip()
                    if not s or s.startswith("#") or "=" not in s:
                        continue
                    k, v = s.split("=", 1)
                    if k.strip() == "GEMINI_API_KEY":
                        return v.strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def load_configured_api_key():
    env_key = str(os.environ.get("GEMINI_API_KEY", "")).strip()
    if env_key:
        return env_key
    cfg = _read_api_key_config()
    key = str(cfg.get("gemini_api_key", "")).strip()
    if key:
        return key
    return _read_dotenv_key()


def load_configured_model():
    cfg = _read_api_key_config()
    model = str(cfg.get("model", "")).strip()
    return model or DEFAULT_GEMINI_MODEL


def save_configured_api_key(api_key):
    cfg = _read_api_key_config()
    cfg["gemini_api_key"] = str(api_key or "").strip()
    if not cfg.get("model"):
        cfg["model"] = DEFAULT_GEMINI_MODEL
    with open(API_KEY_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")

try:
    _conn = sqlite3.connect(DB_FILE)
    for (w,) in _conn.execute("SELECT word FROM signs").fetchall():
        if w and str(w).strip():
            SIGNS_VOCAB.add(str(w).strip().upper())
    _conn.close()
except Exception:
    pass

CONTRACTIONS = {
    "don't": "not", "dont": "not",
    "doesn't": "not", "doesnt": "not",
    "didn't": "not", "didnt": "not",
    "isn't": "not", "isnt": "not",
    "aren't": "not", "arent": "not",
    "wasn't": "not", "wasnt": "not",
    "weren't": "not", "werent": "not",
    "can't": "cannot", "cant": "cannot",
    "won't": "will not", "wont": "will not",
    "haven't": "not", "havent": "not",
    "hasn't": "not", "hasnt": "not",
    "hadn't": "not", "hadnt": "not",
    "i'm": "i", "im": "i",
    "you're": "you", "youre": "you",
    "he's": "he", "hes": "he",
    "she's": "she", "shes": "she",
    "it's": "it", "its": "it",
    "they're": "they", "theyre": "they",
    "i've": "i", "ive": "i",
    "you've": "you", "youve": "you",
    "i'll": "i", "ill": "i",
    "you'll": "you", "youll": "you",
    "he'll": "he", "hell": "he",
    "she'll": "she", "shell": "she",
    "we'll": "we", "well": "we",
    "they'll": "they", "theyll": "they",
    "what's": "what", "whats": "what",
    "that's": "that", "thats": "that",
    "there's": "there", "theres": "there",
    "here's": "here", "heres": "here",
    "who's": "who", "whos": "who",
    "where's": "where", "wheres": "where",
    "when's": "when", "whens": "when",
    "why's": "why", "whys": "why",
    "how's": "how", "hows": "how",
    "let's": "let", "lets": "let",
    "wanna": "want to", "gonna": "going to", "gotta": "must"
}

STOPWORDS = {
    "is", "am", "are", "was", "were", "be", "been", "being",
    "a", "an", "the", "to", "of", "for", "with", "do", "does", "did",
    "will", "would", "should", "could", "shall", "may", "might", "must",
    "have", "has", "had"
}

IRREGULARS = {
    "ate": "eat", "eating": "eat", "eats": "eat", "eaten": "eat",
    "drank": "drink", "drinking": "drink", "drinks": "drink", "drunk": "drink",
    "went": "go", "going": "go", "goes": "go", "gone": "go",
    "saw": "see", "seeing": "see", "sees": "see", "seen": "see",
    "bought": "buy", "buying": "buy", "buys": "buy",
    "reading": "read", "reads": "read",
    "books": "book", "cars": "car", "rules": "rule", "strangers": "stranger",
    "ran": "run", "running": "run", "runs": "run",
    "wrote": "write", "writing": "write", "writes": "write", "written": "write",
    "spoke": "speak", "speaking": "speak", "speaks": "speak", "spoken": "speak",
    "walked": "walk", "walking": "walk", "walks": "walk",
    "learned": "learn", "learning": "learn", "learns": "learn",
    "came": "come", "coming": "come", "comes": "come",
    "made": "make", "making": "make", "makes": "make",
    "took": "take", "taking": "take", "takes": "take", "taken": "take",
    "gave": "give", "giving": "give", "gives": "give", "given": "give",
    "thought": "think", "thinking": "think", "thinks": "think",
    "said": "say", "saying": "say", "says": "say",
    "found": "find", "finding": "find", "finds": "find",
    "got": "get", "getting": "get", "gets": "get", "gotten": "get",
    "met": "meet", "meeting": "meet", "meets": "meet",
    "slept": "sleep", "sleeping": "sleep", "sleeps": "sleep",
    "drove": "drive", "driving": "drive", "drives": "drive", "driven": "drive",
    "swam": "swim", "swimming": "swim", "swims": "swim",
    "flew": "fly", "flying": "fly", "flies": "fly",
    "aching": "ache", "loving": "love", "making": "make", "feeling": "feel", "thinking": "think",
    "children": "child", "men": "man", "women": "woman", "feet": "foot", "teeth": "tooth"
}

TIME_WORDS = {"today", "tomorrow", "yesterday", "now", "later", "morning", "night", "tonight", "afternoon", "evening", "soon"}
WH_WORDS = {"who", "what", "where", "when", "why", "how"}
VALID_SIGN_WORDS = set()

def stem_word(w):
    if w in IRREGULARS:
        return IRREGULARS[w]
    if w in VALID_SIGN_WORDS:
        return w
    if len(w) > 4 and w.endswith("ing"):
        base = w[:-3]
        if (base + "e") in VALID_SIGN_WORDS:
            return base + "e"
        if len(base) > 2 and base[-1] == base[-2]:
            return base[:-1]
        if base in VALID_SIGN_WORDS:
            return base
        return base
    if len(w) > 4 and w.endswith("ed"):
        base = w[:-2]
        if (base + "e") in VALID_SIGN_WORDS:
            return base + "e"
        if len(base) > 2 and base[-1] == base[-2]:
            return base[:-1]
        return base
    if len(w) > 3 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("es"):
        if (w[:-1]) in VALID_SIGN_WORDS:
            return w[:-1]
        stem_es = w[:-2]
        if stem_es.endswith(("s", "x", "z", "ch", "sh")):
            return stem_es
        return w[:-1]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "is", "us")):
        return w[:-1]
    return w

def english_to_asl_gloss(text):
    raw_tokens = re.findall(r"[a-zA-Z0-9']+", text.lower())
    expanded = []
    for tok in raw_tokens:
        if tok in CONTRACTIONS:
            expanded.extend(CONTRACTIONS[tok].split())
        else:
            if tok.endswith("'s"):
                tok = tok[:-2]
            tok = tok.replace("'", "")
            if tok:
                expanded.append(tok)
    
    filtered = [t for t in expanded if t not in STOPWORDS]
    stemmed = [stem_word(t) for t in filtered if t]
    
    times = []
    whs = []
    body = []
    for t in stemmed:
        if t in TIME_WORDS:
            times.append(t)
        elif t in WH_WORDS:
            whs.append(t)
        else:
            body.append(t)
            
    return times + body + whs


NEGATION_WORDS = {"no", "not", "never", "cannot", "cant", "dont", "none", "nothing"}
CACHE_LOCK = threading.Lock()
GLOSS_MEM_CACHE = {}
TRANSCRIPT_MEM_CACHE = {}


def init_cache_db():
    global VALID_SIGN_WORDS
    try:
        with sqlite3.connect(DB_FILE) as sconn:
            VALID_SIGN_WORDS = {str(r[0]).lower().strip() for r in sconn.execute("SELECT word FROM signs").fetchall() if r[0]}
    except Exception:
        VALID_SIGN_WORDS = set()
    with sqlite3.connect(CACHE_DB_FILE) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS gloss_cache ("
            "cache_key TEXT PRIMARY KEY, mode TEXT, payload TEXT, created_at REAL)"
        )
        conn.commit()


def normalize_cache_key(text, mode, duration_sec=None, planner_mode="complete_asl"):
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    if planner_mode == "complete_asl":
        return f"v4:complete:{mode}:{norm}"
    dur_tag = f"{round(float(duration_sec), 1)}" if duration_sec else "auto"
    return f"v4:video:{mode}:{dur_tag}:{norm}"


def get_cached_gloss(text, mode, duration_sec=None, planner_mode="complete_asl"):
    key = normalize_cache_key(text, mode, duration_sec, planner_mode)
    with CACHE_LOCK:
        if key in GLOSS_MEM_CACHE:
            return dict(GLOSS_MEM_CACHE[key], cached=True)
        try:
            with sqlite3.connect(CACHE_DB_FILE) as conn:
                row = conn.execute(
                    "SELECT payload FROM gloss_cache WHERE cache_key = ?", (key,)
                ).fetchone()
                if row:
                    data = json.loads(row[0])
                    GLOSS_MEM_CACHE[key] = data
                    return dict(data, cached=True)
        except Exception:
            pass
    return None


def set_cached_gloss(text, mode, data, duration_sec=None, planner_mode="complete_asl"):
    key = normalize_cache_key(text, mode, duration_sec, planner_mode)
    with CACHE_LOCK:
        GLOSS_MEM_CACHE[key] = data
        try:
            with sqlite3.connect(CACHE_DB_FILE) as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO gloss_cache (cache_key, mode, payload, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (key, mode, json.dumps(data), time.time()),
                )
                conn.commit()
        except Exception:
            pass


def derive_grammar_hint(nmm, negated_indices):
    if nmm == "wh_question":
        return "wh_question"
    if nmm == "yes_no_question":
        return "yn_question"
    if negated_indices:
        return "negation"
    return "neutral"


def with_grammar_fields(payload):
    out = dict(payload)
    hint = derive_grammar_hint(out.get("nmm", "statement"), out.get("negated_indices", []))
    out["grammarType"] = hint
    out["expression"] = hint
    return out


PROCEDURAL_WORDS = {
    "hello", "name", "you", "i", "me", "want", "help", "where", "when",
    "good", "thankyou", "yes", "no", "stop", "again", "please"
}


def is_known_sign(word):
    w = (word or "").strip().lower()
    if not w:
        return False
    return w in VALID_SIGN_WORDS or w.upper() in SIGNS_VOCAB or w in PROCEDURAL_WORDS


def infer_support_gloss(label):
    low = (label or "").lower()
    if any(k in low for k in ("hogwarts", "school", "academy", "college", "university")):
        return "SCHOOL" if is_known_sign("school") else None
    if any(k in low for k in ("magic", "spell", "patronum", "charm", "curse", "wand", "wizard")):
        return "MAGIC" if is_known_sign("magic") else None
    if any(k in low for k in ("london", "city", "town", "village", "paris", "york")):
        return "CITY" if is_known_sign("city") else None
    return "NAME" if is_known_sign("name") else None


def postprocess_action_plan(raw_actions, nmm, negated_indices, skipped=None, duration_sec=None, source_text=None, planner_mode="complete_asl"):
    actions = []
    for act in (raw_actions or []):
        if not isinstance(act, dict):
            continue
        atype = str(act.get("type", "sign")).strip().lower()

        if planner_mode == "complete_asl":
            raw_tok = str(act.get("gloss") or act.get("label") or "").strip().upper()
            for part in raw_tok.replace(" ", "_").split("_"):
                tok = re.sub(r"[^A-Z0-9]", "", part)
                if not tok:
                    continue
                if is_known_sign(tok):
                    actions.append({"type": "sign", "gloss": tok})
                else:
                    actions.append({"type": "spell", "gloss": tok})
            continue

        if atype == "display":
            label = str(act.get("label") or act.get("gloss") or "").strip()
            if not label:
                continue
            cat = str(act.get("category", "entity")).strip().lower()
            if cat not in ("person", "place", "spell", "brand", "entity"):
                cat = "entity"
            sup = str(act.get("support_gloss") or "").strip().upper()
            sup = sup if sup and is_known_sign(sup) else None
            actions.append({"type": "display", "label": label, "category": cat, "support_gloss": sup})
        elif atype == "spell":
            tok = re.sub(r"[^A-Z0-9]", "", str(act.get("gloss") or act.get("label") or "").upper())
            if not tok:
                continue
            if len(tok) > 4:
                actions.append({
                    "type": "display",
                    "label": tok.title(),
                    "category": "entity",
                    "support_gloss": infer_support_gloss(tok),
                })
            else:
                actions.append({"type": "spell", "gloss": tok})
        else:
            raw_tok = str(act.get("gloss") or "").strip().upper()
            for part in raw_tok.replace(" ", "_").split("_"):
                tok = re.sub(r"[^A-Z0-9]", "", part)
                if not tok:
                    continue
                if is_known_sign(tok):
                    actions.append({"type": "sign", "gloss": tok})
                elif len(tok) > 4:
                    actions.append({
                        "type": "display",
                        "label": tok.title(),
                        "category": "entity",
                        "support_gloss": infer_support_gloss(tok),
                    })
                else:
                    actions.append({"type": "spell", "gloss": tok})

    if source_text and not duration_sec:
        existing = {a["gloss"].lower() for a in actions if a.get("type") == "sign" and a.get("gloss")}
        src_words = re.findall(r"[a-zA-Z0-9']+", source_text.lower())
        for sw in src_words:
            if sw in STOPWORDS or sw in existing:
                continue
            stemmed = stem_word(sw)
            cand = stemmed if is_known_sign(stemmed) else (sw if is_known_sign(sw) else None)
            if cand and cand not in existing and cand.upper() not in ("ME", "I"):
                # Preserve explicit signs.db content words (e.g. 'need', 'water') that Gemini dropped
                if cand in ("need", "water", "hospital", "please", "where", "hello", "name", "help", "want", "come", "warn"):
                    actions.append({"type": "sign", "gloss": cand.upper()})
                    existing.add(cand)

    if planner_mode == "realtime_video" and duration_sec and duration_sec > 0:
        max_actions = max(2, min(6, int(round(float(duration_sec) / 0.55))))
        if len(actions) > max_actions:
            actions = actions[:max_actions]

    flat_gloss = []
    for a in actions:
        if a["type"] == "display":
            flat_gloss.append(a["support_gloss"] or re.sub(r"[^A-Z0-9]", "", a["label"].upper()) or "ENTITY")
        else:
            flat_gloss.append(a["gloss"])

    if nmm not in ("statement", "wh_question", "yes_no_question"):
        nmm = "statement"
    valid_neg = [
        int(i) for i in (negated_indices or [])
        if isinstance(i, (int, float)) and 0 <= int(i) < len(actions)
    ]
    return with_grammar_fields({
        "mode": planner_mode,
        "gloss": flat_gloss,
        "actions": actions,
        "skipped": [str(s) for s in (skipped or []) if s],
        "nmm": nmm,
        "negated_indices": valid_neg,
    })


def english_to_asl_gloss_meta(text, duration_sec=None, planner_mode="complete_asl"):
    tokens = [g.upper() for g in english_to_asl_gloss(text)]
    has_wh = any(g.lower() in WH_WORDS for g in tokens)
    raw = (text or "").strip()
    nmm = "wh_question" if has_wh else ("yes_no_question" if raw.endswith("?") else "statement")
    raw_actions = []
    for tok in tokens:
        if is_known_sign(tok):
            raw_actions.append({"type": "sign", "gloss": tok})
        elif planner_mode == "complete_asl":
            raw_actions.append({"type": "spell", "gloss": tok})
        elif len(tok) > 4:
            raw_actions.append({
                "type": "display",
                "label": tok.title(),
                "category": "entity",
                "support_gloss": infer_support_gloss(tok),
            })
        else:
            raw_actions.append({"type": "spell", "gloss": tok})
    negated_indices = [i for i, g in enumerate(tokens) if g.lower() in NEGATION_WORDS]
    return postprocess_action_plan(raw_actions, nmm, negated_indices, [], duration_sec, source_text=text, planner_mode=planner_mode)


def call_gemini_gloss(text, api_key, duration_sec=None, planner_mode="complete_asl"):
    vocab_sample = " ".join(sorted(list(SIGNS_VOCAB))[:200])
    if planner_mode == "complete_asl":
        prompt = (
            "You are a Complete ASL Translator. Translate the ENTIRE English sentence into authentic, complete ASL grammar.\n"
            "Available signs.db vocabulary (prefer these for type='sign'): " + vocab_sample + "\n"
            "High-frequency procedural roots: HELLO NAME YOU ME WANT HELP WHERE WHEN GOOD THANKYOU YES NO STOP AGAIN PLEASE.\n"
            "Strict Rules:\n"
            "1. Follow ASL Time -> Topic -> Comment ordering, move WH-question words to the end, omit articles/linking verbs.\n"
            "2. NEVER drop explicit signs.db words or concepts to fit a short timer (keep WATER, NEED, HOSPITAL, HELP, NAME, PLEASE, COME, WARN, etc.).\n"
            "3. Every action MUST be either type='sign' (for words in signs.db/synonyms) or type='spell' (for proper nouns/OOV words like ARYAN, DUMBLEDORE, HARRY, VOLDEMORT, HOGWARTS).\n"
            "4. NEVER emit type='display' in complete_asl mode.\n"
            "5. Classify nmm strictly as 'wh_question', 'yes_no_question', or 'statement', and return 0-based negated_indices.\n\n"
            f"English: {text}"
        )
    else:
        dur_hint = f"Segment duration budget: {float(duration_sec):.1f}s (~0.55-0.7s per sign; cap to 2-6 core actions so it finishes in time).\n" if duration_sec else "Target 2-6 core actions.\n"
        prompt = (
            "You are a Time-Budgeted ASL Action Planner. Convert the English sentence into ASL actions.\n"
            "Available signs.db vocabulary (prefer these for 'sign'): " + vocab_sample + "\n"
            "High-frequency procedural roots: HELLO NAME YOU ME WANT HELP WHERE WHEN GOOD THANKYOU YES NO STOP AGAIN PLEASE.\n"
            + dur_hint +
            "Strict Rules:\n"
            "1. Prefer type='sign' mapped to signs.db/synonyms (e.g. wizard->MAGIC, castle/Hogwarts->SCHOOL, curse/spell->MAGIC, warned->WARN). NEVER drop explicit signs.db words from the sentence (keep WATER, NEED, HOSPITAL, HELP, NAME, PLEASE, COME, WARN).\n"
            "2. Use type='display' for proper nouns, fantasy spells, cities, or character names > 4 letters or not in signs.db (e.g. Dumbledore, Voldemort, Expecto Patronum, Hogwarts, London). Set label='<Exact Name>', category='person'|'place'|'spell'|'brand', and optional 1-word support_gloss from signs.db (like SCHOOL, MAGIC, CITY, NAME) or null.\n"
            "3. Use type='spell' ONLY for very short names/acronyms <= 4 letters (e.g. RON, UK, OS) if time allows.\n"
            "4. Skip filler words (the, that, a, is, to) and put them in 'skipped'. Replace repeated names with pronouns or skip.\n"
            "5. Classify nmm strictly as 'wh_question', 'yes_no_question', or 'statement', and return 0-based negated_indices.\n\n"
            f"English: {text}"
        )
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "nmm": {
                        "type": "STRING",
                        "enum": ["statement", "wh_question", "yes_no_question"],
                    },
                    "negated_indices": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                    "actions": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "properties": {
                                "type": {"type": "STRING", "enum": ["sign", "display", "spell"]},
                                "gloss": {"type": "STRING"},
                                "label": {"type": "STRING"},
                                "category": {"type": "STRING", "enum": ["person", "place", "spell", "brand", "entity"]},
                                "support_gloss": {"type": "STRING"},
                            },
                            "required": ["type"],
                        },
                    },
                    "skipped": {"type": "ARRAY", "items": {"type": "STRING"}},
                },
                "required": ["nmm", "negated_indices", "actions"],
            },
        },
    }
    try:
        model_name = urllib.parse.quote(load_configured_model(), safe="")
        gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        resp = requests.post(
            f"{gemini_url}?key={urllib.parse.quote(api_key.strip(), safe='')}",
            json=body,
            timeout=8,
        )
        if resp.status_code != 200:
            return None, f"Gemini HTTP {resp.status_code}"
        raw_json = resp.json()
        txt = (
            raw_json.get("candidates", [{}])[0]
            .get("content", {})
            .get("parts", [{}])[0]
            .get("text", "")
        )
        parsed = json.loads(txt)
        raw_actions = parsed.get("actions", [])
        if not isinstance(raw_actions, list):
            return None, "Invalid actions array"
        nmm = parsed.get("nmm", "statement")
        neg_raw = parsed.get("negated_indices", [])
        skipped = parsed.get("skipped", [])
        return postprocess_action_plan(raw_actions, nmm, neg_raw, skipped, duration_sec, source_text=text, planner_mode=planner_mode), None
    except Exception as exc:
        return None, str(exc)


def extract_youtube_id(url_or_id):
    raw = (url_or_id or "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.netloc or "").lower().replace("www.", "")
    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/")[0]
        return vid if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None
    if host.endswith("youtube.com") or host.endswith("youtube-nocookie.com"):
        qs = urllib.parse.parse_qs(parsed.query)
        if "v" in qs and re.fullmatch(r"[A-Za-z0-9_-]{11}", qs["v"][0]):
            return qs["v"][0]
        parts = [p for p in parsed.path.split("/") if p]
        for prefix in ("shorts", "embed", "live", "v"):
            if len(parts) >= 2 and parts[0] == prefix and re.fullmatch(r"[A-Za-z0-9_-]{11}", parts[1]):
                return parts[1]
    return None


def fetch_youtube_transcript(video_id):
    with CACHE_LOCK:
        if video_id in TRANSCRIPT_MEM_CACHE:
            return TRANSCRIPT_MEM_CACHE[video_id], None
    if YouTubeTranscriptApi is None:
        return None, ("youtube-transcript-api is not installed on the server.", 500)
    try:
        api = YouTubeTranscriptApi()
        try:
            fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        except Exception:
            t_list = api.list(video_id)
            first_tr = next(iter(t_list))
            fetched = first_tr.fetch()
        raw_items = list(fetched)
    except Exception as exc:
        msg = str(exc)
        low = msg.lower()
        if "disabled" in low:
            return None, ("Captions are disabled for this YouTube video.", 422)
        if "unavailable" in low:
            return None, ("This YouTube video is unavailable.", 404)
        return None, (f"Could not fetch YouTube captions: {msg}", 422)

    segments = []
    for item in raw_items:
        txt = item.text if hasattr(item, "text") else item.get("text", "")
        txt = html.unescape(re.sub(r"\s+", " ", str(txt))).strip()
        txt = re.sub(r"\[[^\]]+\]", "", txt).strip()
        if not txt:
            continue
        start = float(item.start if hasattr(item, "start") else item.get("start", 0.0))
        dur = float(item.duration if hasattr(item, "duration") else item.get("duration", 2.0))
        end = start + max(0.8, min(dur, 9.0))
        segments.append({"start": round(start, 3), "end": round(end, 3), "text": txt})

    for i in range(len(segments) - 1):
        nxt_start = segments[i + 1]["start"]
        if segments[i]["end"] > nxt_start:
            segments[i]["end"] = round(max(segments[i]["start"] + 0.35, nxt_start), 3)

    if not segments:
        return None, ("No spoken caption segments were found in this transcript.", 422)

    with CACHE_LOCK:
        TRANSCRIPT_MEM_CACHE[video_id] = segments
    return segments, None


class ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class SignLanguageHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header(
            "Content-Security-Policy",
            "frame-ancestors 'self' https://www.youtube.com https://youtube.com https://m.youtube.com chrome-extension://*",
        )
        super().end_headers()

    def send_json_response(self, data, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        if isinstance(data, str):
            self.wfile.write(data.encode("utf-8"))
        else:
            self.wfile.write(json.dumps(data).encode("utf-8"))

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/save-key":
            client_ip = self.client_address[0] if self.client_address else ""
            if client_ip not in ("127.0.0.1", "::1", "localhost"):
                self.send_json_response({"status": "error", "error": "Localhost only"}, status=403)
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(max(0, length)).decode("utf-8") if length > 0 else "{}"
                payload = json.loads(raw or "{}")
            except Exception:
                self.send_json_response({"status": "error", "error": "Invalid JSON body"}, status=400)
                return
            api_key = str(payload.get("api_key", "")).strip()
            try:
                save_configured_api_key(api_key)
                self.send_json_response({"status": "ok", "has_key": bool(api_key), "model": load_configured_model()})
            except Exception as exc:
                self.send_json_response({"status": "error", "error": str(exc)}, status=500)
            return

        if parsed.path == "/api/gloss":
            try:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(max(0, length)).decode("utf-8") if length > 0 else "{}"
                payload = json.loads(raw or "{}")
            except Exception:
                self.send_json_response({"status": "error", "error": "Invalid JSON body"}, status=400)
                return

            api_key = str(payload.get("api_key", "")).strip() or load_configured_api_key()
            raw_mode = str(payload.get("mode", "")).strip().lower()
            has_durations = isinstance(payload.get("durations"), list) and len(payload.get("durations")) > 0
            has_dur_sec = payload.get("duration_sec") is not None
            if raw_mode in ("complete_asl", "realtime_video"):
                planner_mode = raw_mode
            elif has_durations or has_dur_sec:
                planner_mode = "realtime_video"
            else:
                planner_mode = "complete_asl"

            def plan_one(sentence_text, dur_sec):
                s = str(sentence_text or "").strip()
                if not s:
                    return {
                        "source": "fallback", "mode": planner_mode, "text": "", "gloss": [], "actions": [],
                        "skipped": [], "nmm": "statement", "negated_indices": [],
                        "grammarType": "neutral", "expression": "neutral",
                    }
                if api_key:
                    cached = get_cached_gloss(s, "gemini", dur_sec, planner_mode)
                    if cached:
                        return {"text": s, **with_grammar_fields(cached)}
                    ai_res, err = call_gemini_gloss(s, api_key, dur_sec, planner_mode)
                    if ai_res:
                        result = {"source": "gemini", **with_grammar_fields(ai_res)}
                        set_cached_gloss(s, "gemini", result, dur_sec, planner_mode)
                        return {"text": s, "cached": False, **result}
                    fb_cached = get_cached_gloss(s, "fallback_v4", dur_sec, planner_mode)
                    if fb_cached:
                        return {"text": s, "fallback_reason": err, **with_grammar_fields(fb_cached)}
                    fb = {"source": "fallback", **english_to_asl_gloss_meta(s, dur_sec, planner_mode)}
                    set_cached_gloss(s, "fallback_v4", fb, dur_sec, planner_mode)
                    return {"text": s, "fallback_reason": err, "cached": False, **fb}

                fb_cached = get_cached_gloss(s, "fallback_v4", dur_sec, planner_mode)
                if fb_cached:
                    return {"text": s, **with_grammar_fields(fb_cached)}
                fb = {"source": "fallback", **english_to_asl_gloss_meta(s, dur_sec, planner_mode)}
                set_cached_gloss(s, "fallback_v4", fb, dur_sec, planner_mode)
                return {"text": s, "cached": False, **fb}

            sentences = payload.get("sentences")
            if isinstance(sentences, list):
                durations = payload.get("durations") if isinstance(payload.get("durations"), list) else []
                results = []
                for idx, s in enumerate(sentences):
                    d = durations[idx] if idx < len(durations) else None
                    results.append(plan_one(s, d))
                self.send_json_response({"status": "ok", "results": results})
                return

            text = str(payload.get("text", "")).strip()
            dur_sec = payload.get("duration_sec")
            self.send_json_response({"status": "ok", **plan_one(text, dur_sec)})
            return

        self.send_json_response({"status": "error", "error": "Unknown POST route"}, status=404)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)

        # Route: /api/config-status
        if parsed.path == "/api/config-status":
            has_key = bool(load_configured_api_key())
            self.send_json_response(
                {
                    "has_key": has_key,
                    "provider": "gemini" if has_key else "none",
                    "model": load_configured_model(),
                }
            )
            return

        # Route: /api/youtube-transcript?url=<youtube_url_or_id>
        if parsed.path == "/api/youtube-transcript":
            raw_url = params.get("url", [""])[0]
            video_id = extract_youtube_id(raw_url)
            if not video_id:
                self.send_json_response(
                    {"status": "error", "error": "Invalid YouTube URL or 11-character video ID."},
                    status=400,
                )
                return
            segments, err = fetch_youtube_transcript(video_id)
            if err:
                msg, code = err
                self.send_json_response({"status": "error", "error": msg, "video_id": video_id}, status=code)
                return
            self.send_json_response({"status": "ok", "video_id": video_id, "segments": segments})
            return

        # Route: /api/gloss?text=<sentence>
        if parsed.path == "/api/gloss":
            text = params.get("text", [""])[0]
            meta = english_to_asl_gloss_meta(text)
            self.send_json_response(
                {
                    "status": "ok",
                    "source": "fallback",
                    "text": text,
                    "glosses": [g.lower() for g in meta["gloss"]],
                    **meta,
                }
            )
            return

        # Route: /api/sign?word=<word>
        if parsed.path == "/api/sign":
            word = params.get("word", [""])[0].lower().strip()
            if word and re.fullmatch(r"[a-z0-9_-]+", word):
                with sqlite3.connect(DB_FILE) as conn:
                    row = conn.execute("SELECT data FROM signs WHERE LOWER(TRIM(word)) = ?", (word,)).fetchone()
                if row:
                    try:
                        clip_data = json.loads(row[0])
                        self.send_json_response({"status": "found", "word": word, "clip": clip_data})
                        return
                    except Exception:
                        pass

                # Check disk file (validated against path traversal)
                clips_dir = os.path.realpath("motion_clips")
                filepath = os.path.realpath(os.path.join(clips_dir, f"{word}.json"))
                if filepath.startswith(clips_dir + os.sep) and os.path.exists(filepath):
                    with open(filepath, "r", encoding="utf-8") as f:
                        data = f.read()
                    self.send_json_response({"status": "found", "word": word, "clip": json.loads(data)})
                    return
            self.send_json_response({"status": "not_found", "word": word}, status=404)
            return

        # Route: /motion_clips/<word>.json
        if parsed.path.startswith("/motion_clips/") and parsed.path.endswith(".json"):
            word = parsed.path[len("/motion_clips/"):-len(".json")].lower().strip()
            if not word or not re.fullmatch(r"[a-z0-9_-]+", word):
                self.send_json_response({"error": "not found", "word": word}, status=404)
                return

            with sqlite3.connect(DB_FILE) as conn:
                row = conn.execute("SELECT data FROM signs WHERE LOWER(TRIM(word)) = ?", (word,)).fetchone()

            if row:
                self.send_json_response(row[0])
                return
            else:
                clips_dir = os.path.realpath("motion_clips")
                filepath = os.path.realpath(os.path.join(clips_dir, f"{word}.json"))
                if filepath.startswith(clips_dir + os.sep) and os.path.exists(filepath):
                    with open(filepath, "r", encoding="utf-8") as f:
                        data = f.read()
                    self.send_json_response(data)
                    return
                self.send_json_response({"error": "not found", "word": word}, status=404)
                return

        # Route: /download/asl-extension.zip
        if parsed.path == "/download/asl-extension.zip":
            try:
                from build_extension_zip import build_extension_zip_bytes
                req_host = (self.headers.get("Host") or "").strip()
                is_local = (not req_host) or req_host.startswith("localhost") or req_host.startswith("127.0.0.1")
                if not is_local:
                    proto = (self.headers.get("X-Forwarded-Proto") or "https").split(",")[0].strip()
                    zip_bytes = build_extension_zip_bytes(f"{proto}://{req_host}")
                elif os.path.exists("asl-extension.zip"):
                    with open("asl-extension.zip", "rb") as f:
                        zip_bytes = f.read()
                else:
                    zip_bytes = build_extension_zip_bytes("http://localhost:8000")
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", 'attachment; filename="asl-extension.zip"')
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.end_headers()
                self.wfile.write(zip_bytes)
            except Exception as exc:
                self.send_json_response({"status": "error", "error": str(exc)}, status=500)
            return

        # Default static file handling for index.html, avatar.glb, etc.
        super().do_GET()


if __name__ == "__main__":
    init_cache_db()
    with ThreadingHTTPServer(("0.0.0.0", PORT), SignLanguageHandler) as httpd:
        print(f"Server serving 'signs.db' on http://0.0.0.0:{PORT}")
        httpd.serve_forever()