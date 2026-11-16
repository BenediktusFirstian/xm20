"""xm20_ui.py - small shared bits for the Tk apps: colours, beep, connection status line."""
import threading
import time

BG, FG, DIM, PANEL = "#1e272e", "#f5f6fa", "#808e9b", "#2f3640"
GREEN, ORANGE, RED, BLUE, PURPLE, GREY = "#05c46b", "#ffa801", "#ff3f34", "#0fbcf9", "#a55eea", "#57606f"
FONT = "Segoe UI"
LEVEL_COLORS = {"deep focus": "#05c46b", "focused": "#7bed9f", "distracted": "#ffa801",
                "much distracted": "#ff3f34", "unknown": "#3d3d3d", "artifact": "#57606f"}

try:
    import winsound

    def beep(freq=880, ms=180):
        """Non-blocking beep through the default sound device (the band itself, if paired as a headset)."""
        threading.Thread(target=lambda: winsound.Beep(int(freq), int(ms)), daemon=True).start()
except ImportError:  # not Windows
    def beep(freq=880, ms=180):
        print("\a", end="", flush=True)


def connection_status(stream):
    """(text, colour, connected, contact) for a one-line status label. contact is "good", "weak" or "off",
    judged from the signal itself (stream.contact), not from the band's poorSignal: on a weak contact the band
    says "off skin" although the signal, with the mains hum filtered out, is still usable."""
    connected = stream.status in ("streaming", "sim") and bool(stream.raw) and time.time() - stream.raw[-1][0] < 3
    contact, hum = stream.contact()
    if not connected:
        return f"NOT CONNECTED   {stream.status}", RED, False, contact
    if contact == "off":
        return "OFF SKIN   no usable signal", RED, True, contact
    if contact == "weak":
        return f"WEAK CONTACT   usable, hum {hum:.0f} filtered out", ORANGE, True, contact
    return "signal GOOD", GREEN, True, contact


def mmss(seconds):
    seconds = int(seconds)
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
