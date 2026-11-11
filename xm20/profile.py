"""
xm20/profile.py - who is using the band: the name rule and the "current user" shared by all XM20 programs.

    from xm20.profile import current_user, set_current, slug, SHARED, is_shared

    current_user()          # the last name used by collect / focus / drone / adapt, or None
    set_current("alice")    # remember a name (data/profiles/current.txt)
    slug("Alice B")         # 'Alice_B': the file-safe form used for focus data, models and logs

There are no baseline profiles any more (removed 2026-11-11): the focus collector is the only calibration step,
and the focus model's session re-centring does the job the eyes-open baseline used to do.
"""
import os
import re

from .paths import PROFILE_DIR
CURRENT_FILE = os.path.join(PROFILE_DIR, "current.txt")
SHARED = "user"     # the shared person: focus model pooled from everyone (see focus_model.rebuild_shared)


def slug(name: str) -> str:
    """File-safe form of a user's name. The ONE naming rule for focus data, models and logs."""
    s = re.sub(r"[^A-Za-z0-9_\- ]+", "", name or "").strip().replace(" ", "_")
    if not s or s.lower() == SHARED:      # "User", "USER" and no name at all are the shared person
        return SHARED
    return s


def is_shared(name) -> bool:
    return slug(name) == SHARED


def current_user():
    try:
        with open(CURRENT_FILE, encoding="utf-8") as fh:
            name = fh.read().strip()
        return name or None
    except OSError:
        return None


def set_current(name: str):
    if is_shared(name):                   # choosing the shared "user" never changes who the current user is
        return
    os.makedirs(PROFILE_DIR, exist_ok=True)
    with open(CURRENT_FILE, "w", encoding="utf-8") as fh:
        fh.write(slug(name))


if __name__ == "__main__":
    print("current user:", current_user())
