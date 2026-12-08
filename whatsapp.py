"""Put a post into your channel's or community's message box in WhatsApp Web. You press Send; this never does.

WhatsApp Web changes its page now and then. If filling stops working, fix SEL here.
"""
import os
import queue
import re
import threading

import groups

SEL = {
    "logged_in": "#pane-side",
    "channels_tab": '[aria-label="Channels"], [title="Channels"]',
    "header": "#main header",
    "composer": '#main footer [contenteditable="true"]',
    "attach": '#main footer [aria-label="Attach"], #main footer [title="Attach"], '
              '#main footer [data-icon="plus"], #main footer [data-icon="plus-rounded"], '
              '#main footer [data-icon="clip"]',
    # the photos-and-videos input; the image-only one makes stickers
    "media_input": 'input[type="file"][accept*="video"]',
    "caption": '[contenteditable="true"][aria-label*="caption" i], '
               '[contenteditable="true"][aria-placeholder*="caption" i], '
               '[contenteditable="true"][aria-label="Type a message"]:not(footer *)',
}
PROFILE = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "MavericPulse", "browser")


class WhatsAppError(Exception):
    """A message that can be shown to the user as it is."""


class WhatsApp:
    """One browser window, driven from its own thread (Playwright needs a single thread)."""

    def __init__(self, profile=PROFILE, url="https://web.whatsapp.com/", headless=False,
                 login_wait=180, wait=30):
        self.profile, self.url, self.headless = profile, url, headless
        self.login_wait, self.wait = login_wait * 1000, wait * 1000
        self.jobs = queue.Queue()
        self.playwright = self.context = self.page = None
        threading.Thread(target=self._work, daemon=True).start()

    def fill(self, channel, text, media="", community=False):
        self._submit(lambda: self._fill(channel, text, media, community))

    def run(self, job):
        """Run job(page) on a freshly loaded, logged-in WhatsApp Web."""
        def work():
            self._open()
            self.page.bring_to_front()
            self.page.goto(self.url)      # back to the chat list, whatever was open
            self._wait_login()
            self.page.set_default_timeout(self.wait * 2)
            try:
                job(self.page)
            finally:
                self.page.set_default_timeout(self.wait)

        self._submit(work)

    def close(self):
        self._submit(self._close)

    def _submit(self, work):
        done, result = threading.Event(), []
        self.jobs.put((work, done, result))
        done.wait()
        if result:
            raise result[0]

    # ---------- worker thread ----------
    def _work(self):
        while True:
            work, done, result = self.jobs.get()
            try:
                work()
            except WhatsAppError as exc:
                result.append(exc)
            except SystemExit as exc:
                result.append(WhatsAppError(str(exc)))
            except Exception as exc:      # Playwright errors are long; the first line says enough
                result.append(WhatsAppError(f"WhatsApp Web did not respond as expected: "
                                            f"{str(exc).splitlines()[0]}"))
            finally:
                done.set()

    def _open(self):
        if self.page is not None:
            try:
                self.page.evaluate("1")
                return
            except Exception:      # the window was closed
                self._close()
        from playwright.sync_api import sync_playwright
        self.playwright = sync_playwright().start()
        os.makedirs(self.profile, exist_ok=True)
        error = None
        for browser in ("chrome", "msedge"):
            try:
                self.context = self.playwright.chromium.launch_persistent_context(
                    self.profile, channel=browser, headless=self.headless, no_viewport=True, locale="en-US")
                break
            except Exception as exc:
                error = exc
        else:
            self._close()
            raise WhatsAppError(f"Could not start Chrome or Edge: {str(error).splitlines()[0]}")
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.set_default_timeout(self.wait)
        self.page.goto(self.url)

    def _close(self):
        for thing, method in ((self.context, "close"), (self.playwright, "stop")):
            try:
                if thing:
                    getattr(thing, method)()
            except Exception:
                pass
        self.playwright = self.context = self.page = None

    def _wait_login(self):
        try:
            self.page.locator(SEL["logged_in"]).wait_for(timeout=self.login_wait)
        except Exception as exc:
            raise WhatsAppError("WhatsApp Web is not logged in. Scan the QR code in the browser window "
                                "with your phone, then try again.") from exc

    def _on_channel(self, channel, timeout=1500):
        """True only if the open chat's title is exactly the channel name."""
        title = self.page.locator(SEL["header"]).get_by_text(channel, exact=True).first
        try:
            title.wait_for(timeout=timeout)
            return True
        except Exception:
            return False

    def _search(self, name):
        """Find a chat that is further down the list than WhatsApp has drawn."""
        box = self.page.locator(groups.SEL["chat_search"]).first
        try:
            box.click(timeout=1500)
            box.fill(name)
            self.page.locator(SEL["logged_in"]).get_by_title(name, exact=True).first.click(timeout=self.wait / 3)
        except Exception:
            pass
        try:
            box.fill("", timeout=1500)
        except Exception:
            pass

    def _fill(self, channel, text, media, community=False):
        if media and not os.path.exists(media):
            raise WhatsAppError("The image or video file has moved. Choose it again.")
        self._open()
        page = self.page
        page.bring_to_front()
        self._wait_login()

        if not self._on_channel(channel):
            try:      # a group (or recent chat) is in the chat list
                page.locator(SEL["logged_in"]).get_by_title(channel, exact=True).first.click(timeout=1500)
            except Exception:
                pass
        if not self._on_channel(channel):
            self._search(channel)
        if not community and not self._on_channel(channel):
            try:      # best effort; opening the channel by hand works too
                page.locator(SEL["channels_tab"]).first.click(timeout=self.wait / 3)
                page.get_by_title(channel, exact=True).or_(
                    page.get_by_text(channel, exact=True)).first.click(timeout=self.wait / 3)
            except Exception:
                pass
        kind = "community" if community else "channel"
        if not self._on_channel(channel, self.wait / 3):
            raise WhatsAppError(f"Could not find the {kind} '{channel}'. Open it yourself in the "
                                "WhatsApp Web window, then click the button again.")

        box = page.locator(SEL["composer"]).first
        try:
            box.wait_for()
        except Exception as exc:
            raise WhatsAppError(f"The {kind} has no message box. Check that this account is an admin "
                                f"of the {kind}.") from exc
        if box.inner_text().strip():
            raise WhatsAppError("The message box already has text in it. Send or clear it first.")

        if media:
            page.locator(SEL["attach"]).first.click()
            page.locator(SEL["media_input"]).first.set_input_files(media)
            box = page.locator(SEL["caption"]).last
            box.wait_for()
        self._type(box, text)

    def _type(self, box, text):
        box.click()
        lines = text.split("\n")
        for number, line in enumerate(lines):
            if line:
                self.page.keyboard.insert_text(line)
            if number < len(lines) - 1:
                # Shift+Enter is a new line. A plain Enter would SEND, so it is never pressed.
                self.page.keyboard.press("Shift+Enter")
        first = next((line for line in lines if line.strip()), "")
        # emojis can be redrawn as pictures, so compare plain characters only
        plain = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        if plain(first) not in plain(box.inner_text()):
            raise WhatsAppError("The text did not appear in the message box.")
