#!/usr/bin/env python3
"""
map_words_to_db.py
Maps numeric SignAvatars clips (e.g., 00333.json) to their English word glosses
using WLASL_v0.3.json and saves them directly into 'signs.db' and 'motion_clips/<word>.json'.
"""

import os
import json
import sqlite3

WLASL_JSON = "WLASL_v0.3.json"
CLIPS_DIR = "motion_clips"
DB_FILE = "signs.db"

if not os.path.exists(WLASL_JSON):
    print(f"[ERROR] Cannot find {WLASL_JSON} in current directory.")
    exit(1)

with open(WLASL_JSON, "r", encoding="utf-8") as f:
    wlasl_data = json.load(f)

# Build a lookup map: video_id -> gloss word
id_to_gloss = {}
for entry in wlasl_data:
    gloss = entry.get("gloss", "").strip().lower().replace("/", "_").replace(" ", "_")
    for inst in entry.get("instances", []):
        vid_id = str(inst.get("video_id", "")).strip()
        if vid_id and vid_id not in id_to_gloss:
            id_to_gloss[vid_id] = gloss

print(f"Loaded {len(id_to_gloss)} video-to-word mappings from WLASL.")

# Connect to signs.db
conn = sqlite3.connect(DB_FILE)
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS signs (word TEXT PRIMARY KEY, data TEXT)")

mapped_count = 0
for filename in os.listdir(CLIPS_DIR):
    if not filename.endswith(".json"):
        continue

    stem = os.path.splitext(filename)[0]
    
    # Check if this file is a numeric ID from the dataset
    if stem in id_to_gloss:
        word = id_to_gloss[stem]
        filepath = os.path.join(CLIPS_DIR, filename)

        try:
            with open(filepath, "r", encoding="utf-8") as fh:
                payload = json.load(fh)

            # Update word attribute in payload
            payload["word"] = word.upper()
            json_str = json.dumps(payload, separators=(",", ":"))

            # 1. Insert into SQLite signs.db
            cur.execute("INSERT OR REPLACE INTO signs VALUES (?, ?)", (word, json_str))

            # 2. Also save as motion_clips/<word>.json for direct disk fallback
            word_filepath = os.path.join(CLIPS_DIR, f"{word}.json")
            with open(word_filepath, "w", encoding="utf-8") as out_fh:
                out_fh.write(json_str)

            mapped_count += 1
        except Exception as err:
            print(f"Error processing {filename}: {err}")

conn.commit()
conn.close()

print(f"\nSuccessfully mapped {mapped_count} signs into '{DB_FILE}' and '{CLIPS_DIR}/<word>.json'!")