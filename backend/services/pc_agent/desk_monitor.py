"""Interactive Windows launcher. Sign in before playing, then show only the HUD."""
import ssl

import httpx

# Same direct owner origin as the encrypted dashboard. Never send a login
# to the supervisor's plain HTTP listener, a redirect, or a system proxy.
ORIGIN = "https://192.168.86.210:8443"
MONITOR = "/api/automation/desk-monitor"


def display(snapshot):
    room, desk = snapshot["room"], snapshot["desk"]
    desktop, screen, hue = snapshot["desktop"], snapshot["screen"], snapshot["hue"]
    live = hue["fresh"] is True
    lamps = []
    for key, name in (("shade", "Shade"), ("glass", "Glass"), ("gradient", "Gradient")):
        reading = hue[key]
        lamp = reading if live and reading["available"] is True else {}
        ct = lamp.get("ct")
        lamps.append({
            "name": name,
            "on": lamp.get("on"),
            "brightness_pct": lamp.get("brightness"),
            "ct_kelvin": round(1_000_000 / ct) if ct else None,
            "color": (lamp.get("points") or [None])[0] if lamp.get("on") and not ct else None,
        })
    screen_live = screen["fresh"] is True
    pc_live = desktop["fresh"] is True
    gradient = hue["gradient"]
    points = gradient["points"] if lamps[-1]["on"] is True and not gradient["ct"] else []
    reason = screen["reason"] or screen["outcome"] or "unknown"
    if not screen_live:
        reason = "No fresh screen"
    if not pc_live:
        reason = "Desktop stale"
    if not live:
        reason = "Hue unavailable"
    pending = desktop["pending"] if pc_live else None
    if pending and desktop.get("pending_age_s") is not None:
        pending = f"{pending} {int(desktop['pending_age_s'])}s"
    return {
        "room": room["mode"],
        "desk": (desk["mode"] or "present") if desk["qualified"] else "unconfirmed",
        "foreground": desktop.get("foreground") if pc_live else None,
        "committed": desktop["committed"] if pc_live else None,
        "pending": pending,
        "screen_activity": screen["activity"] if screen_live else None,
        "screen_points": screen["swatches"] if screen_live else [],
        "hue_points": list(reversed(points)),  # Physical top is last on this lamp.
        "lamps": lamps,
        "age_s": screen["age_s"],
        "hue_age_s": hue["age_s"],
        "reason": reason.replace("_", " "),
        "stale": not (live and screen_live and pc_live),
    }


def watch(client, prompt, run):
    # Check the trusted listener first. Never prompt on a certificate failure.
    client.get("/api/owner/session").raise_for_status()
    password = prompt()
    if not password:
        return
    try:
        client.post("/api/owner/session", json={"password": password}).raise_for_status()
    finally:
        del password

    def fetch():
        response = client.get(MONITOR)
        response.raise_for_status()
        return display(response.json())

    try:
        fetch()  # Surface setup/version errors before the user switches to the game.
        run(fetch)
    finally:
        client.delete("/api/owner/session").raise_for_status()


def main():
    from tkinter import Tk, messagebox, simpledialog

    from backend.services.pc_agent.desk_overlay import run, stop_if_running

    if stop_if_running():
        return

    # Share one Tcl interpreter across sign-in and display on Windows.
    root = Tk()
    root.withdraw()

    def prompt():
        return simpledialog.askstring(
            "HomeHub sign-in", "HomeHub owner password for this session",
            show="*", parent=root,
        )

    try:
        with httpx.Client(
            base_url=ORIGIN, headers={"Origin": ORIGIN}, timeout=4,
            trust_env=False, verify=ssl.create_default_context(), follow_redirects=False,
        ) as client:
            watch(client, prompt, lambda fetch: run(fetch, parent=root))
    except Exception as exc:
        message = "Check the secure HomeHub connection and certificate trust."
        if isinstance(exc, httpx.HTTPStatusError):
            if exc.request.method == "DELETE":
                message = "Could not confirm monitor sign-out."
            elif exc.response.status_code == 404:
                message = "The server needs the desk monitor update."
            else:
                message = "HomeHub denied the request or is unavailable."
        messagebox.showerror("HomeHub monitor setup", message, parent=root)
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
