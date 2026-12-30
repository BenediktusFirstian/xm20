"""
activity.py - what a person did with the band lately, for the home window: the days of this week on which
something was recorded, and the latest focus log, nap, breathing break and calibration.

    from xm20.activity import summary
    s = summary("ben")      # s.week: seven Day, Monday first; s.recent: four Recent; s.line: one sentence

It only reads, and only the small files: the focus logs (data/focus_log), the nap notes (data/nap/*.nap.json),
the breathing log and the list of calibration sessions. Whatever was read from a made-up signal is left out, as
everywhere else. Nothing here brings in the focus model's code, so it is quick enough for a window; a file is
read again only when it has changed.
"""
import csv
import json
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from . import paths
from .profile import is_shared, slug

KINDS = ("focus", "nap", "breathe", "collect")
TITLES = {"focus": "Focus", "nap": "Nap", "breathe": "Breathing break", "collect": "Calibration"}
WHERE = {"focus": "Start Focus level, on Beside your work", "nap": "Start the Nap recorder, on Sessions",
         "breathe": "Start a Breathing break, on Sessions", "collect": "Start a Calibration, on Sessions"}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
FOCUSED = ("focused", "deep focus")


@dataclass(frozen=True)
class Day:
    day: date
    did: tuple          # which of KINDS were recorded on it
    today: bool


@dataclass(frozen=True)
class Recent:
    kind: str           # one of KINDS
    title: str
    value: str          # the large figure; "" when there is nothing yet
    detail: str
    when: str           # "today", "yesterday", "9 Dec"; "" when there is nothing yet


@dataclass(frozen=True)
class Summary:
    week: tuple
    recent: tuple
    line: str


_kept = {}              # path -> (its time and size, what was read from it)


def _read(path, read, nothing):
    """read(path), remembered until the file changes. `nothing` when it is not there or cannot be read."""
    try:
        st = os.stat(path)
    except OSError:
        return nothing
    stamp = (st.st_mtime_ns, st.st_size)
    if path not in _kept or _kept[path][0] != stamp:
        try:
            _kept[path] = (stamp, read(path))
        except (OSError, ValueError, KeyError, TypeError, csv.Error):
            _kept[path] = (stamp, nothing)
    return _kept[path][1]


def _focus_file(path):
    total = clean = focused = 0
    with open(path, newline="") as fh:
        rows = csv.reader(fh)
        col = {name: i for i, name in enumerate(next(rows, []))}
        level, artifact, sim = col.get("level"), col.get("artifact"), col.get("sim")
        for r in rows:
            if sim is not None and len(r) > sim and r[sim] == "1":
                continue                                # a made-up signal says nothing about the person's day
            total += 1
            if artifact is not None and len(r) > artifact and r[artifact] == "1":
                continue
            clean += 1
            focused += level is not None and len(r) > level and r[level] in FOCUSED
    return total, clean, focused


def focus_day(path):
    """One day's focus log: (seconds logged, of those without an artifact, of those focused or deep focus)."""
    return _read(path, _focus_file, (0, 0, 0))


def focus_days(user):
    """{day: path} of a person's focus logs."""
    folder, out = os.path.join(paths.FOCUS_LOG_DIR, slug(user)), {}
    try:
        names = os.listdir(folder)
    except OSError:
        return out
    for name in names:
        try:
            out[date.fromisoformat(name[:-4])] = os.path.join(folder, name)
        except ValueError:
            pass
    return out


def _nap_file(path):
    with open(path, encoding="utf-8") as fh:
        nap = json.load(fh)
    if nap.get("sim"):
        return None
    return datetime.fromisoformat(nap["started"]), max(0.0, (nap["t_end"] - nap["t_start"]) / 60)


def naps(user):
    """[(when it started, minutes)] of a person's recorded naps, oldest first."""
    folder = os.path.join(paths.NAP_DIR, slug(user))
    try:
        names = [n for n in os.listdir(folder) if n.endswith(".nap.json")]
    except OSError:
        return []
    return sorted(nap for nap in (_read(os.path.join(folder, n), _nap_file, None) for n in names) if nap)


def _table(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _when(row, column):
    try:
        return datetime.fromisoformat(row.get(column) or "")
    except ValueError:
        return None


def breaths(user):
    """[(when, minutes, breaths a minute)] of a person's breathing breaks, oldest first."""
    out = []
    for r in _read(os.path.join(paths.DATA_DIR, "breathe_log.csv"), _table, []):
        when = _when(r, "time")
        if when and r.get("user") and slug(r["user"]) == slug(user):
            try:
                out.append((when, float(r.get("minutes") or 0), r.get("rate") or ""))
            except ValueError:
                pass
    return sorted(out)


def calibrations(user):
    """[when] of a person's calibration sessions recorded from the band, oldest first."""
    rows = _read(os.path.join(paths.FOCUS_DATA_DIR, "sessions.csv"), _table, [])
    return sorted(when for when in (_when(r, "created") for r in rows
                                    if r.get("sim") != "1" and slug(r.get("user") or "") == slug(user)) if when)


def minutes(m):
    return "under 1 min" if m < 1 else f"{m:.0f} min" if m < 90 else f"{m / 60:.1f} h"


def day_words(day, today):
    gap = (today - day).days
    if gap in (0, 1):
        return ("today", "yesterday")[gap]
    return f"{day.day} {MONTHS[day.month - 1]}" + ("" if day.year == today.year else f" {day.year}")


def count(n, one):
    return f"{n} {one}" + ("" if n == 1 else "s")


def summary(user, today=None):
    """What `user` recorded: this week's days (Monday first), the latest of each kind, and one sentence."""
    today = today or date.today()
    monday = today - timedelta(days=today.weekday())
    week = [monday + timedelta(days=i) for i in range(7)]
    nobody = not user or is_shared(user)
    logs = {} if nobody else focus_days(user)
    slept, breathed, sessions = ([], [], []) if nobody else (naps(user), breaths(user), calibrations(user))

    did = {day: set() for day in week}
    focus_s = 0
    for day in week:
        seconds = focus_day(logs[day])[0] if day in logs else 0
        focus_s += seconds
        if seconds:
            did[day].add("focus")
    for kind, days in (("nap", [w.date() for w, _m in slept]), ("breathe", [w.date() for w, _m, _r in breathed]),
                       ("collect", [w.date() for w in sessions])):
        for day in days:
            if day in did:
                did[day].add(kind)
    parts = ([f"{minutes(focus_s / 60)} of focus logged"] if focus_s else []) + \
        [count(n, one) for n, one in ((sum(w.date() in did for w, _m in slept), "nap"),
                                      (sum(w.date() in did for w, _m, _r in breathed), "breathing break"),
                                      (sum(w.date() in did for w in sessions), "calibration")) if n]
    words = ", ".join(parts) + "."
    line = ("Choose a person to see their week." if nobody else
            words[0].upper() + words[1:] if parts else "Nothing recorded this week yet.")

    recent = {kind: Recent(kind, TITLES[kind], "", WHERE[kind], "") for kind in KINDS}
    for day in sorted(logs, reverse=True):
        total, clean, focused = focus_day(logs[day])
        if total:
            share = f"{focused / clean * 100:.0f}% focused" if clean else "no clean signal"
            recent["focus"] = Recent("focus", TITLES["focus"], share, f"{minutes(total / 60)} logged",
                                     day_words(day, today))
            break
    if slept:
        when, m = slept[-1]
        recent["nap"] = Recent("nap", TITLES["nap"], minutes(m), count(len(slept), "nap") + " recorded",
                               day_words(when.date(), today))
    if breathed:
        when, m, rate = breathed[-1]
        recent["breathe"] = Recent("breathe", TITLES["breathe"], minutes(m),
                                   f"{rate} breaths a minute" if rate else count(len(breathed), "break"),
                                   day_words(when.date(), today))
    if sessions:
        has_model = os.path.exists(os.path.join(paths.MODEL_DIR, f"{slug(user)}_focus.json"))
        recent["collect"] = Recent("collect", TITLES["collect"], count(len(sessions), "session"),
                                   "your focus model is trained" if has_model else "no focus model yet",
                                   day_words(sessions[-1].date(), today))
    return Summary(tuple(Day(day, tuple(k for k in KINDS if k in did[day]), day == today) for day in week),
                   tuple(recent[kind] for kind in KINDS), line)
