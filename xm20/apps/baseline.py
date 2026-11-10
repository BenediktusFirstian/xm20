"""
xm20.py baseline - per-user baseline collector for the XM20 headband.

  python xm20.py baseline                 # normal: asks for a name, guides the user
  python xm20.py baseline --sim           # fake data, no band
  python xm20.py baseline --auto alice    # no prompts, runs the protocol, saves, closes (testing)

Protocol (about 90 s)
  1. contact check      wait until signal quality is good for 3 s in a row
  2. eyes OPEN   20 s   look at the dot, relax           (first 3 s discarded)
  3. eyes CLOSED 20 s   beep to close, double beep to open (first 3 s discarded)
  4. clench x3          on cue, calibrates the clench threshold
  5. blink  x3          on cue, calibrates the blink threshold
Seconds containing a clench, blink, big movement or poor contact are rejected.

Saves profiles/<name>.json (used by the viewer and Flappy), appends
profiles/history.csv, and makes <name> the current user.
"""
import math
import statistics
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
from datetime import datetime

from xm20.stream import XM20Stream, FS
from xm20.features import features, FEATURE_KEYS
from xm20.profile import save_profile, list_profiles, current_user, PROFILE_DIR

SIM = "--sim" in sys.argv
AUTO = sys.argv[sys.argv.index("--auto") + 1] if "--auto" in sys.argv and len(sys.argv) > sys.argv.index("--auto") + 1 else None

EO_S, EC_S, DISCARD_S = 20, 20, 3
INTRO_S = 4
N_CLENCH, N_BLINK, CUE_GAP, CUE_WIN = 3, 3, 3.0, 1.5
CONTACT_GOOD_S, CONTACT_TIMEOUT_S = 3, 60

BG, FG, DIM = "#1e272e", "#f5f6fa", "#808e9b"
GREEN, ORANGE, RED, BLUE = "#05c46b", "#ffa801", "#ff3f34", "#0fbcf9"

try:
    import winsound

    def beep(freq=880, ms=180):
        threading.Thread(target=lambda: winsound.Beep(freq, ms), daemon=True).start()
except ImportError:  # not Windows
    def beep(freq=880, ms=180):
        print("\a", end="", flush=True)


class BaselineApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("XM20 baseline" + (" (simulation)" if SIM else ""))
        self.geometry("860x600")
        self.configure(bg=BG)
        self.resizable(False, False)
        self.stream = XM20Stream(sim=SIM).start()

        self.status = tk.Label(self, text="", bg=BG, fg=DIM, font=("Segoe UI", 11))
        self.status.pack(pady=(14, 0))
        self.instr = tk.Label(self, text="", bg=BG, fg=FG, font=("Segoe UI", 26, "bold"), wraplength=780, justify="center")
        self.instr.pack(pady=(26, 6))
        self.sub = tk.Label(self, text="", bg=BG, fg=DIM, font=("Segoe UI", 13), wraplength=760, justify="center")
        self.sub.pack()
        self.count = tk.Label(self, text="", bg=BG, fg=FG, font=("Segoe UI", 72, "bold"))
        self.count.pack(pady=4)
        self.dot = tk.Canvas(self, width=40, height=40, bg=BG, highlightthickness=0)
        self.dot.create_oval(8, 8, 32, 32, fill=BLUE, outline="")
        style = ttk.Style(self)
        style.theme_use("default")
        style.configure("x.Horizontal.TProgressbar", troughcolor="#2f3640", background=BLUE, thickness=14)
        self.bar = ttk.Progressbar(self, length=620, mode="determinate", style="x.Horizontal.TProgressbar")
        self.bar.pack(pady=(10, 0))
        self.btn = tk.Button(self, text="", bg="#485460", fg=FG, font=("Segoe UI", 12), relief="flat", padx=16, pady=6)
        self.summary = tk.Text(self, height=14, width=92, bg="#2f3640", fg=FG, font=("Consolas", 10), relief="flat")

        # name screen
        self.name_frame = tk.Frame(self, bg=BG)
        tk.Label(self.name_frame, text="Your name", bg=BG, fg=FG, font=("Segoe UI", 14)).grid(row=0, column=0, sticky="w")
        self.name_var = tk.StringVar(value=current_user() or "")
        self.entry = tk.Entry(self.name_frame, textvariable=self.name_var, font=("Segoe UI", 16), width=22)
        self.entry.grid(row=1, column=0, pady=6, sticky="w")
        tk.Button(self.name_frame, text="Start baseline", command=self.start, bg=BLUE, fg="white",
                  font=("Segoe UI", 13, "bold"), relief="flat", padx=18, pady=6).grid(row=1, column=1, padx=14)
        users = list_profiles()
        if users:
            tk.Label(self.name_frame, text="existing: " + ", ".join(users), bg=BG, fg=DIM, font=("Segoe UI", 10)).grid(row=2, column=0, columnspan=2, sticky="w")
        tk.Label(self.name_frame, text=f"profiles are saved in {PROFILE_DIR}", bg=BG, fg=DIM, font=("Segoe UI", 9)).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.phase = "name"
        self.phase_t0 = time.time()
        self.samples = {"eo": [], "ec": []}
        self.peaks = {"clench": {}, "blink": {}}
        self.cued = set()
        self.good_since = None
        self.force = False
        self.last_sample_t = 0
        self.result = None
        self.show_name()
        self.after(100, self.tick)
        self.protocol("WM_DELETE_WINDOW", self.close)
        if AUTO:
            self.name_var.set(AUTO)
            self.after(500, self.start)

    # ------------------------------------------------------------ screens
    def show_name(self):
        self.instr.config(text="XM20 baseline")
        self.sub.config(text=f"About 90 seconds: {EO_S} s eyes open, {EC_S} s eyes closed, then {N_CLENCH} clenches and {N_BLINK} blinks.\n"
                             "Sit comfortably, band on bare forehead skin, phone app closed.")
        self.count.config(text="")
        self.name_frame.pack(pady=10)
        self.entry.focus_set()

    def start(self):
        name = self.name_var.get().strip()
        if not name:
            self.sub.config(text="Please type a name first.", fg=ORANGE)
            return
        self.user = name
        self.name_frame.pack_forget()
        self.set_phase("contact")

    def set_phase(self, phase):
        self.phase = phase
        self.phase_t0 = time.time()
        self.cued.clear()
        self.btn.pack_forget()
        self.dot.pack_forget()
        self.bar["value"] = 0
        self.sub.config(fg=DIM)
        if phase == "contact":
            self.instr.config(text="Checking electrode contact")
            self.sub.config(text="Adjust the band until the signal reads GOOD for 3 seconds.\nA little moisture on the forehead helps.")
        elif phase == "eo_intro":
            self.instr.config(text="Next: eyes OPEN")
            self.sub.config(text="Look at the blue dot, breathe normally, try not to blink or move.")
            self.dot.pack()
        elif phase == "eo":
            self.instr.config(text="Eyes OPEN, look at the dot")
            self.sub.config(text="relax, keep still")
            self.dot.pack()
            beep(880, 150)
        elif phase == "ec_intro":
            self.instr.config(text="Next: eyes CLOSED")
            self.sub.config(text="Close your eyes at the long beep. Keep them closed until you hear two beeps.")
        elif phase == "ec":
            self.instr.config(text="Eyes CLOSED")
            self.sub.config(text="keep them closed, relax your face")
            beep(660, 600)
        elif phase == "clench":
            self.instr.config(text="Calibrating clench")
            self.sub.config(text=f"Clench your jaw firmly for a second each time you see CLENCH ({N_CLENCH} times).")
            beep(880, 120)
        elif phase == "blink":
            self.instr.config(text="Calibrating blink")
            self.sub.config(text=f"Blink once, deliberately, each time you see BLINK ({N_BLINK} times).")
        elif phase == "done":
            self.finish()

    # ------------------------------------------------------------ main loop
    def tick(self):
        s = self.stream
        now = time.time()
        el = now - self.phase_t0
        sig = s.latest.get("poorSignal", 200)
        connected = s.status in ("streaming", "sim") and s.raw and now - s.raw[-1][0] < 3
        if not connected:
            st = f"NOT CONNECTED   {s.status}"
            col = RED
        elif sig >= 200:
            st, col = "OFF SKIN   no electrode contact", RED
        elif sig >= 50:
            st, col = f"POOR CONTACT   signal {sig}/200", ORANGE
        elif sig > 0:
            st, col = f"signal ok ({sig})", ORANGE
        else:
            st, col = "signal GOOD", GREEN
        self.status.config(text=st + f"      samples {s.samples}", fg=col)

        if self.phase == "contact":
            good = connected and sig == 0
            self.good_since = (self.good_since or now) if good else None
            held = now - self.good_since if self.good_since else 0
            self.count.config(text=f"{min(held, CONTACT_GOOD_S):.0f}/{CONTACT_GOOD_S}", fg=GREEN if good else DIM)
            self.bar["value"] = min(100, held / CONTACT_GOOD_S * 100)
            if held >= CONTACT_GOOD_S or self.force or (SIM and connected):
                self.set_phase("eo_intro")
            elif el > CONTACT_TIMEOUT_S and not self.btn.winfo_ismapped():
                self.btn.config(text="Contact still poor. Continue anyway", command=lambda: setattr(self, "force", True))
                self.btn.pack(pady=6)
        elif self.phase in ("eo_intro", "ec_intro"):
            left = INTRO_S - el
            self.count.config(text=f"{math.ceil(left)}", fg=FG)
            if left <= 0:
                self.set_phase("eo" if self.phase == "eo_intro" else "ec")
        elif self.phase in ("eo", "ec"):
            dur = EO_S if self.phase == "eo" else EC_S
            left = dur - el
            self.count.config(text=f"{math.ceil(max(left, 0))}", fg=FG)
            self.bar["value"] = min(100, el / dur * 100)
            if now - self.last_sample_t >= 1.0 and len(s.raw) >= 2 * FS and connected:
                self.last_sample_t = now
                m, _, _ = features([v for _, v in list(s.raw)[-2 * FS:]], s.latest)
                rejected = (m["p2p"] > 600 or s.seconds_since_clench() < 1.5
                            or now - s.last_blink < 1.0 or m["signal"] >= 25 or el < DISCARD_S)
                self.samples[self.phase].append((m, rejected))
                acc = sum(1 for _, r in self.samples[self.phase] if not r)
                self.sub.config(text=("relax, keep still" if self.phase == "eo" else "keep them closed, relax your face")
                                + f"      clean seconds: {acc}")
            if left <= 0:
                if self.phase == "eo":
                    self.set_phase("ec_intro")
                else:
                    beep(880, 150)
                    self.after(250, lambda: beep(880, 150))
                    self.set_phase("clench")
        elif self.phase in ("clench", "blink"):
            n = N_CLENCH if self.phase == "clench" else N_BLINK
            i = int(el // CUE_GAP)
            within = el - i * CUE_GAP
            total = n * CUE_GAP
            self.bar["value"] = min(100, el / total * 100)
            if i < n:
                if within < 1.0:
                    self.count.config(text=self.phase.upper() + "!", fg=ORANGE)
                    if i not in self.cued:
                        self.cued.add(i)
                        beep(1200 if self.phase == "clench" else 1000, 120)
                else:
                    self.count.config(text="relax", fg=DIM)
                if within < CUE_WIN:
                    lvl = s.last_hf if self.phase == "clench" else s.last_lf
                    self.peaks[self.phase][i] = max(self.peaks[self.phase].get(i, 0.0), lvl)
            if el >= total + 0.5:
                self.set_phase("blink" if self.phase == "clench" else "done")
        if self.phase != "done":
            self.after(100, self.tick)

    # ------------------------------------------------------------ results
    def finish(self):
        s = self.stream
        res = {}
        for cond in ("eo", "ec"):
            rows = self.samples[cond]
            acc = [m for m, r in rows if not r]
            used = acc if len(acc) >= 3 else [m for m, _ in rows]
            mean = {k: (statistics.fmean(m[k] for m in used) if used else 0.0) for k in FEATURE_KEYS}
            sd = {k: (statistics.pstdev([m[k] for m in used]) if len(used) > 1 else 0.0) for k in FEATURE_KEYS}
            res[cond] = {"mean": mean, "sd": sd, "n": len(used), "n_rejected": len(rows) - len(acc), "fallback": len(acc) < 3}
        a_eo, a_ec = res["eo"]["mean"]["Alpha"], res["ec"]["mean"]["Alpha"]
        react = a_ec / a_eo if a_eo > 0 else 0.0
        acc_ratio = (res["eo"]["n"] + res["ec"]["n"]) / max(1, len(self.samples["eo"]) + len(self.samples["ec"]))
        if react >= 1.3 and acc_ratio >= 0.6:
            quality, advice = "good", "Clear alpha response with eyes closed. Baseline is trustworthy."
        elif react >= 1.1:
            quality, advice = "weak", "Small alpha response. Usable, but redo with better contact or a calmer room if results look odd."
        else:
            quality, advice = "no alpha response", "Alpha did not rise with eyes closed. Check band position and contact, then redo."
        quiet_hf, quiet_lf = s.quiet_levels()
        quiet_hf, quiet_lf = quiet_hf or 15.0, quiet_lf or 30.0

        def calib(peaks, quiet, factor):
            vals = sorted(v for v in peaks.values() if v > 0)
            peak = statistics.median(vals) if vals else 0.0
            if peak > quiet * 1.5:
                thr = math.sqrt(quiet * peak)        # geometric mean of quiet and clench
            else:
                thr = quiet * factor                 # no usable cue data: keep the default rule
            sens = max(0.3, min(4.0, thr / (factor * quiet)))
            return {"quiet": round(quiet, 2), "peak": round(peak, 2), "threshold": round(thr, 2), "sensitivity": round(sens, 2)}

        clench = calib(self.peaks["clench"], quiet_hf, 3.5)
        blink = calib(self.peaks["blink"], quiet_lf, 4.0)
        profile = {
            "name": self.user,
            "created": datetime.now().isoformat(timespec="seconds"),
            "device": dict(s.device_info),
            "protocol": {"eyes_open_s": EO_S, "eyes_closed_s": EC_S, "discard_s": DISCARD_S, "sim": SIM},
            "eyes_open": res["eo"], "eyes_closed": res["ec"],
            "alpha_reactivity": round(react, 3), "quality": quality,
            "clench": {"quiet_hf": clench["quiet"], "peak_hf": clench["peak"], "threshold_hf": clench["threshold"], "sensitivity": clench["sensitivity"]},
            "blink": {"quiet_lf": blink["quiet"], "peak_lf": blink["peak"], "threshold_lf": blink["threshold"], "sensitivity": blink["sensitivity"]},
        }
        path = save_profile(profile)
        self.result = profile
        eo, ec = res["eo"]["mean"], res["ec"]["mean"]
        lines = [
            f"Saved {path}",
            "",
            f"Quality          : {quality.upper()}   alpha reactivity x{react:.2f}",
            f"                   {advice}",
            f"Clean seconds    : eyes open {res['eo']['n']} (rejected {res['eo']['n_rejected']}), "
            f"eyes closed {res['ec']['n']} (rejected {res['ec']['n_rejected']})",
            "",
            f"                   eyes open   eyes closed",
            f"Alpha share      : {eo['Alpha']*100:6.1f}%     {ec['Alpha']*100:6.1f}%",
            f"Beta share       : {eo['Beta']*100:6.1f}%     {ec['Beta']*100:6.1f}%",
            f"Theta share      : {eo['Theta']*100:6.1f}%     {ec['Theta']*100:6.1f}%",
            f"alpha/beta       : {eo['relax']:6.2f}      {ec['relax']:6.2f}",
            f"attention        : {eo['attention']:6.0f}      {ec['attention']:6.0f}",
            f"meditation       : {eo['meditation']:6.0f}      {ec['meditation']:6.0f}",
            "",
            f"Clench threshold : {clench['threshold']} (quiet {clench['quiet']}, clench {clench['peak']})  -> Flappy sensitivity {clench['sensitivity']}",
            f"Blink threshold  : {blink['threshold']} (quiet {blink['quiet']}, blink {blink['peak']})",
        ]
        self.instr.config(text=f"Done, {self.user}")
        self.sub.config(text="This profile is now the current user for the viewer and Flappy.", fg=GREEN if quality == "good" else ORANGE)
        self.count.config(text="")
        self.bar.pack_forget()
        self.summary.delete("1.0", "end")
        self.summary.insert("1.0", "\n".join(lines))
        self.summary.pack(pady=8)
        self.btn.config(text="Close", command=self.close)
        self.btn.pack()
        print("\n".join(lines))
        if AUTO:
            self.after(2500, self.close)

    def close(self):
        self.stream.stop()
        self.destroy()


def main():
    app = BaselineApp()
    try:
        app.mainloop()
    except KeyboardInterrupt:        # Ctrl+C in the terminal: still disconnect cleanly so the band is free
        app.stream.stop()


if __name__ == "__main__":
    main()
