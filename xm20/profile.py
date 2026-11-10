"""
xm20_profile.py - per-user baseline profiles shared by all XM20 programs.

    from xm20.profile import load_profile, save_profile, list_profiles, current_user, set_current

    p = load_profile()              # current user's profile dict, or None
    p = load_profile("alice")       # a specific user
    list_profiles()                 # ['alice', 'bob']
    save_profile(profile_dict)      # writes profiles/<name>.json, appends history.csv, sets current

Profile layout (see xm20_baseline.py):
  name, created, device, protocol,
  eyes_open   {mean:{feature:..}, sd:{feature:..}, n, n_rejected}
  eyes_closed {same}
  alpha_reactivity, quality,
  clench, blink   only in profiles made before the baseline dropped the clench / blink calibration
"""
import csv
import json
import os
import re
from datetime import datetime

from .paths import PROFILE_DIR
CURRENT_FILE = os.path.join(PROFILE_DIR, "current.txt")
HISTORY_FILE = os.path.join(PROFILE_DIR, "history.csv")


def slug(name: str) -> str:
    """File-safe form of a user's name. The ONE naming rule for profiles, focus data, models and logs,
    so a person's baseline and focus model always line up."""
    s = re.sub(r"[^A-Za-z0-9_\- ]+", "", name or "").strip().replace(" ", "_")
    if not s or s.lower() == SHARED:      # "User", "USER" and no name at all are the shared profile
        return SHARED
    return s


SHARED = "user"     # the shared person: baseline and focus model pooled from everyone (see focus_model.rebuild_shared)


def is_shared(name) -> bool:
    return slug(name) == SHARED


_slug = slug


def profile_path(name: str) -> str:
    return os.path.join(PROFILE_DIR, _slug(name) + ".json")


def list_profiles():
    if not os.path.isdir(PROFILE_DIR):
        return []
    return sorted(f[:-5] for f in os.listdir(PROFILE_DIR) if f.endswith(".json"))


def current_user():
    try:
        with open(CURRENT_FILE, encoding="utf-8") as fh:
            name = fh.read().strip()
        return name or None
    except OSError:
        return None


def set_current(name: str):
    os.makedirs(PROFILE_DIR, exist_ok=True)
    with open(CURRENT_FILE, "w", encoding="utf-8") as fh:
        fh.write(_slug(name))


def load_profile(name: str = None):
    name = name or current_user()
    if not name:
        return None
    try:
        with open(profile_path(name), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return None


def save_profile(profile: dict, make_current: bool = True) -> str:
    os.makedirs(PROFILE_DIR, exist_ok=True)
    profile["name"] = _slug(profile["name"])
    profile.setdefault("created", datetime.now().isoformat(timespec="seconds"))
    path = profile_path(profile["name"])
    # keep previous baselines of the same user
    old = load_profile(profile["name"])
    hist = (old or {}).get("previous", [])
    if old:
        hist.append({k: old.get(k) for k in ("created", "alpha_reactivity", "quality", "eyes_open", "eyes_closed", "clench", "blink")})
    profile["previous"] = hist[-20:]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(profile, fh, indent=2)
    _append_history(profile)
    if make_current:
        set_current(profile["name"])
    return path


def _append_history(p: dict):
    eo, ec = p.get("eyes_open", {}).get("mean", {}), p.get("eyes_closed", {}).get("mean", {})
    row = {
        "created": p.get("created"), "name": p.get("name"), "quality": p.get("quality"),
        "alpha_reactivity": round(p.get("alpha_reactivity", 0), 3),
        "alpha_eo": round(eo.get("Alpha", 0), 4), "alpha_ec": round(ec.get("Alpha", 0), 4),
        "relax_eo": round(eo.get("relax", 0), 3), "engage_eo": round(eo.get("engage", 0), 3),
        "attention_eo": round(eo.get("attention", 0), 1), "meditation_eo": round(eo.get("meditation", 0), 1),
        # kept so older history.csv files keep their columns; new baselines no longer calibrate clench
        "clench_sensitivity": round(p["clench"]["sensitivity"], 2) if p.get("clench", {}).get("sensitivity") else "",
        "firmware": p.get("device", {}).get("firmware", ""),
    }
    new = not os.path.exists(HISTORY_FILE)
    with open(HISTORY_FILE, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row.keys()))
        if new:
            w.writeheader()
        w.writerow(row)


def baseline_stats(profile: dict, condition: str = "eyes_open"):
    """Return (mean_dict, sd_dict) for a condition, or ({}, {})."""
    c = (profile or {}).get(condition, {})
    return c.get("mean", {}), c.get("sd", {})


if __name__ == "__main__":
    print("profiles dir:", PROFILE_DIR)
    print("users       :", list_profiles())
    print("current     :", current_user())
    p = load_profile()
    if p:
        print(json.dumps({k: p[k] for k in ("name", "created", "alpha_reactivity", "quality")}, indent=2))
