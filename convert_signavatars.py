#!/usr/bin/env python3
"""
convert_signavatars.py — SignAvatars .pkl -> motion_clips/*.json
in the exact shape the 3D Sign Assistant frontend reads.

Environment note
----------------
The SignAvatars .pkl files were serialized on a CUDA machine. Loading them
on a CPU-only machine requires two things:

  1. Override torch.storage._load_from_bytes to force map_location='cpu'
     when reconstructing each nested storage.
  2. Read the outer pickle directly with pickle.load(f) instead of
     torch.load(path), because torch.load's wrapper re-triggers the CUDA
     device check before the storage override can take effect.

Verified working on Python 3.14 + CPU-only torch.
"""

import io
import os
import glob
import json
import math
import pickle
import numpy as np
import torch


# ===========================================================================
# THE FIX — force CPU on nested storage loads.
# ===========================================================================
torch.storage._load_from_bytes = lambda b: torch.load(
    io.BytesIO(b),
    map_location="cpu",
    weights_only=False,
)


# ===========================================================================
# Configuration
# ===========================================================================
PKL_DIR = r"C:\Projects\EDI\NEW start\wlasl_pkls_cropFalse_defult_shape"
OUT_DIR = "motion_clips"
os.makedirs(OUT_DIR, exist_ok=True)


# ===========================================================================
# SMPL-X kinematic tree
#
# Joint indices (0..21) for the body:
#   0  pelvis      1  L_hip      2  R_hip      3  spine1
#   4  L_knee      5  R_knee     6  spine2     7  L_ankle
#   8  R_ankle     9  spine3     10 L_foot     11 R_foot
#   12 neck        13 L_collar  14 R_collar  15 head
#   16 L_shoulder  17 R_shoulder 18 L_elbow   19 R_elbow
#   20 L_wrist     21 R_wrist
# ===========================================================================
PARENT = [-1, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 9, 9, 12, 13, 14, 16, 17, 18, 19]

# MANO hand joint order in the SignAvatars file:
#   index (0,1,2), middle (3,4,5), pinky (6,7,8), ring (9,10,11), thumb (12,13,14)
# -1 means the joint is attached to the wrist.
HAND_PARENT = [-1, 0, 1, -1, 3, 4, -1, 6, 7, -1, 9, 10, -1, 12, 13]

# Frontend expects curls in this order.
FRONTEND_FINGERS = ["thumb", "index", "middle", "ring", "pinky"]

# MANO order in the file, used to look up the right three joints per finger.
MANO_ORDER = ["index", "middle", "pinky", "ring", "thumb"]

# Rest-pose directions per side, in SMPL-X canonical frame (Y-up, Z-forward).
REST = {
    "R": {
        "u":    np.array([ 1.0,  0.0, 0.0]),
        "f":    np.array([ 1.0,  0.0, 0.0]),
        "h":    np.array([ 1.0,  0.0, 0.0]),
        "palm": np.array([ 0.0, -1.0, 0.0]),
    },
    "L": {
        "u":    np.array([-1.0,  0.0, 0.0]),
        "f":    np.array([-1.0,  0.0, 0.0]),
        "h":    np.array([-1.0,  0.0, 0.0]),
        "palm": np.array([ 0.0, -1.0, 0.0]),
    },
}


# ===========================================================================
# Rotation helpers
# ===========================================================================
def aa_to_R(aa):
    """Axis-angle (3,) -> rotation matrix (3,3). Rodrigues formula."""
    theta = float(np.linalg.norm(aa))
    if theta < 1e-8:
        return np.eye(3)
    k = aa / theta
    K = np.array([
        [0.0, -k[2], k[1]],
        [k[2], 0.0, -k[0]],
        [-k[1], k[0], 0.0],
    ])
    return np.eye(3) + math.sin(theta) * K + (1 - math.cos(theta)) * (K @ K)


def world_body_rotations(global_aa, body_aa):
    """Compose world rotations for the 22 body joints."""
    world = np.zeros((22, 3, 3))
    world[0] = aa_to_R(global_aa)
    for j in range(1, 22):
        world[j] = world[PARENT[j]] @ aa_to_R(body_aa[j - 1])
    return world


def world_hand_rotations(hand_aa, wrist_world_R):
    """Compose world rotations for the 15 hand joints (MANO order)."""
    world = np.zeros((15, 3, 3))
    for i in range(15):
        local = aa_to_R(hand_aa[i])
        if HAND_PARENT[i] == -1:
            world[i] = wrist_world_R @ local
        else:
            world[i] = world[HAND_PARENT[i]] @ local
    return world


def direction(R, rest_dir):
    """Apply a rotation matrix to a rest direction and normalize."""
    v = R @ rest_dir
    n = float(np.linalg.norm(v))
    return [0.0, 0.0, 1.0] if n < 1e-8 else (v / n).tolist()


def curl_from_hand(hand_aa, finger_name):
    """Total rotation magnitude across a finger's 3 joints, mapped to [0,1]."""
    base = MANO_ORDER.index(finger_name) * 3
    total = sum(float(np.linalg.norm(hand_aa[base + i])) for i in range(3))
    # ~2 rad total is a fully closed finger.
    return float(np.clip(total / 2.0, 0.0, 1.0))


# ===========================================================================
# Frame conversion
# ===========================================================================
def convert_frame(global_aa, body_aa, lh_aa, rh_aa):
    """Turn one SMPL-X pose vector into the frontend's per-side pose dict."""
    body_world = world_body_rotations(global_aa, body_aa)

    out = {}
    for side, wrist_j, R_sh, R_el, hand_aa in (
        ("R", 21, body_world[17], body_world[19], rh_aa),
        ("L", 20, body_world[16], body_world[18], lh_aa),
    ):
        R_wr = body_world[wrist_j]
        out[side] = {
            "u":    direction(R_sh, REST[side]["u"]),
            "f":    direction(R_el, REST[side]["f"]),
            "h":    direction(R_wr, REST[side]["h"]),
            "palm": direction(R_wr, REST[side]["palm"]),
            "curl": [curl_from_hand(hand_aa, fn) for fn in FRONTEND_FINGERS],
        }
    return out


# ===========================================================================
# Per-file conversion
# ===========================================================================
def load_pkl(path):
    """Load a CUDA-saved SignAvatars pkl on a CPU-only machine."""
    with open(path, "rb") as f:
        return pickle.load(f)


def convert_pkl(path, word):
    data = load_pkl(path)
    smplx = data["smplx"]
    if isinstance(smplx, torch.Tensor):
        smplx = smplx.detach().cpu().numpy()
    smplx = np.asarray(smplx)

    T = smplx.shape[0]
    poses = []
    for t in range(T):
        f = smplx[t]
        poses.append(convert_frame(
            f[0:3],                     # global_orient
            f[3:66].reshape(21, 3),     # body_pose
            f[66:111].reshape(15, 3),   # left_hand_pose
            f[111:156].reshape(15, 3),  # right_hand_pose
        ))

    return {
        "word": word.upper(),
        "source": "SignAvatars",
        "frame_count": T,
        "fps": 30,
        "poses": poses,
    }


# ===========================================================================
# Batch driver
# ===========================================================================
def main():
    pkls = sorted(glob.glob(os.path.join(PKL_DIR, "*.pkl")))
    print(f"Found {len(pkls)} pkl files\n")
    ok = fail = skip = 0

    for i, p in enumerate(pkls, 1):
        stem = os.path.splitext(os.path.basename(p))[0]
        out = os.path.join(OUT_DIR, f"{stem}.json")

        if os.path.exists(out):
            skip += 1
            continue

        try:
            payload = convert_pkl(p, stem)
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, separators=(",", ":"))
            print(f"[{i}/{len(pkls)}] {stem}: OK ({payload['frame_count']} frames)")
            ok += 1
        except Exception as e:
            print(f"[{i}/{len(pkls)}] {stem}: FAILED — {e}")
            fail += 1

    print(f"\nDone. {ok} new, {skip} cached, {fail} failed.")
    print(f"Output: {OUT_DIR}/")


if __name__ == "__main__":
    main()
