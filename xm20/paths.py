"""Where the toolkit keeps its files. Everything generated lives under data/ and models/ (both git-ignored)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
PROFILE_DIR = os.path.join(DATA_DIR, "profiles")        # baseline profiles, one JSON per user
FOCUS_DATA_DIR = os.path.join(DATA_DIR, "focus")        # labelled focus/relax sessions per user
FOCUS_LOG_DIR = os.path.join(DATA_DIR, "focus_log")     # per-second live focus logs per user
SESSION_DIR = os.path.join(DATA_DIR, "sessions")        # viewer session summaries
RAW_DIR = os.path.join(DATA_DIR, "raw")                 # raw EEG / esense CSV appends, scan logs
MODEL_DIR = os.path.join(ROOT, "models")                # trained focus SVMs per user
SOUNDS_DIR = os.path.join(ROOT, "sounds")               # optional user WAVs for adapt (e.g. sounds/rain.wav)


def ensure_dirs():
    for d in (DATA_DIR, PROFILE_DIR, FOCUS_DATA_DIR, FOCUS_LOG_DIR, SESSION_DIR, RAW_DIR, MODEL_DIR):
        os.makedirs(d, exist_ok=True)
