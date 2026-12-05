"""Maveric Pulse: a web-style window to plan and write channel posts. You press Send in WhatsApp."""
import ctypes
import os
import sys

import webview

import backend

DATA = os.path.join(os.path.expanduser("~"), "Documents", "Maveric Pulse")


def page():
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(base, "web", "index.html"), encoding="utf-8") as f:
        return f.read()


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
    sys.exit(main())
