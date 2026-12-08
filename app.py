"""Maveric Pulse: a web-style window to plan and write channel posts. You press Send in WhatsApp."""
import ctypes
import os
import sys
import tempfile

import webview

import backend
import whatsapp

DATA = os.path.join(os.path.expanduser("~"), "Documents", "Maveric Pulse")


def page():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(base, "web", "index.html"), encoding="utf-8") as f:
        return f.read()


def selftest():
    """Check that this build can start Chrome or Edge. Writes the result to a file in the temp folder."""
    result = os.path.join(tempfile.gettempdir(), "maveric_pulse_selftest.txt")
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
            browser = whatsapp.WhatsApp(profile=profile, url="data:text/html,<div id=pane-side>ok</div>",
                                        headless=True, login_wait=30)
            browser.run(lambda page: None)
            browser.close()
        text = "OK"
    except Exception as exc:
        text = f"FAILED: {exc}"
    with open(result, "w", encoding="utf-8") as f:
        f.write(text)
    return 0 if text == "OK" else 1


def main():
    try:
        api = backend.Backend(DATA)
    except (OSError, ValueError) as exc:
        ctypes.windll.user32.MessageBoxW(None, f"Could not read the saved data in {DATA}:\n{exc}",
                                         "Maveric Pulse", 0x10)
        return 1
    api._window = webview.create_window(
        "Maveric Pulse", html=page(), js_api=api, width=1280, height=820, min_size=(1000, 640),
        confirm_close=True, text_select=True)
    webview.start(localization={"global.quitConfirmation":
                                "Reminders only work while the app is open. Close anyway?"})
    return 0


if __name__ == "__main__":
    sys.exit(selftest() if "--selftest" in sys.argv else main())
