"""What the web page can ask the app to do. Every public method returns a plain dict."""
import base64
import ctypes
import datetime as dt
import functools
import io
import os
import subprocess
import threading
import urllib.parse
import webbrowser
from ctypes import wintypes

import ai
import contacts
import groups
import keys
import library
import planner
import updater
import whatsapp
from version import VERSION


GROUP_DELAY = 60      # seconds to wait between two groups
MAX_GROUP = 1023      # WhatsApp allows 1024 members, and you are one of them


class Refused(Exception):
    """A message that can be shown to the user as it is."""


def api(method):
    @functools.wraps(method)
    def call(self, *args):
        try:
            return {"ok": True, **(method(self, *args) or {})}
        except (Refused, ai.AIError, whatsapp.WhatsAppError, updater.UpdateError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:      # the page must always get an answer
            return {"ok": False, "error": f"Something went wrong: {exc}"}
    return call


def set_clipboard(text):
    kernel, user = ctypes.windll.kernel32, ctypes.windll.user32
    kernel.GlobalAlloc.restype = kernel.GlobalLock.restype = ctypes.c_void_p
    kernel.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel.GlobalLock.argtypes = kernel.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
    data = text.encode("utf-16-le") + b"\0\0"
    if not user.OpenClipboard(None):
        raise Refused("The clipboard is busy. Try again.")
    try:
        user.EmptyClipboard()
        handle = kernel.GlobalAlloc(0x0002, len(data))
        ctypes.memmove(kernel.GlobalLock(handle), data, len(data))
        kernel.GlobalUnlock(handle)
        user.SetClipboardData(13, handle)      # 13 = Unicode text
    finally:
        user.CloseClipboard()


# attributes start with "_" so that pywebview exposes only the methods to the page
class Backend:
    def __init__(self, folder, wa=None):
        self._folder = folder
        self._store = planner.Store(folder)
        self._library = library.Library(folder)
        self._contacts = contacts.Contacts(folder)
        self._job = {"running": False, "log": [], "stop": threading.Event()}
        self._wa = wa
        self._window = None
        self._lock = threading.RLock()

    # ---------- reading ----------
    def _post_view(self, post):
        overdue = post["status"] != planner.POSTED and planner.when(post) < dt.datetime.now()
        return {"to": planner.CHANNEL, "repeat": planner.ONCE, **post, "overdue": overdue,
                "media_name": os.path.basename(post["image"])}

    def _item_view(self, item):
        return {**item, "expired": library.expired(item, dt.date.today())}

    @api
    def state(self):
        saved = keys.load(self._folder)
        with self._lock:
            return {
                "posts": [self._post_view(p) for p in sorted(self._store.posts, key=planner.when)],
                "items": [self._item_view(i) for i in self._library.items],
                "settings": dict(self._store.settings),
                "contacts": [dict(c) for c in self._contacts.people],
                "invited_today": self._contacts.invited_today(),
                "added_today": self._contacts.added_today(),
                "limits": {"add": contacts.ADD_LIMIT, "invite": contacts.INVITE_LIMIT},
                "has_key": {name: bool(saved.get(name)) for name in ai.PROVIDERS},
                "choices": {"categories": planner.CATEGORIES, "kinds": library.KINDS,
                            "targets": planner.TARGETS, "repeats": planner.REPEATS,
                            "languages": ai.LANGUAGES, "providers": ai.PROVIDERS,
                            "claude_models": ai.CLAUDE_MODELS, "gemini_models": ai.GEMINI_MODELS,
                            "max_images": ai.MAX_IMAGES},
                "version": VERSION,
                "tomorrow": (dt.date.today() + dt.timedelta(days=1)).isoformat(),
            }

    @api
    def due(self):
        with self._lock:
            return {"posts": [self._post_view(p) for p in planner.due(self._store.posts, dt.datetime.now())]}

    @api
    def attention(self):
        """Bring the window forward when a post is due."""
        ctypes.windll.user32.MessageBeep(0x40)
        if self._window:
            self._window.restore()

    # ---------- posts ----------
    def _find(self, post_id):
        return next((p for p in self._store.posts if p["id"] == post_id), None)

    def _check_ready(self, text, items, day):
        if not text.strip():
            raise Refused("Write the post first.")
        if planner.blanks(text):
            raise Refused("Fill in or remove these first: " + ", ".join(planner.blanks(text)))
        gone = self._library.expired_titles(items, day)
        if gone:
            raise Refused("These will have expired by then: " + ", ".join(gone))

    @api
    def save_post(self, data, status):
        if status not in (planner.DRAFT, planner.READY, planner.POSTED):
            raise Refused("Unknown status.")
        post = planner.new_post(data["date"], data["time"], data["category"], data["text"],
                                bool(data["referral"]), data.get("image", ""))
        try:
            planner.when(post)
        except ValueError as exc:
            raise Refused("Choose a date and a time.") from exc
        post["status"], post["items"] = status, list(data.get("items", []))
        post["to"], post["repeat"] = data.get("to", planner.CHANNEL), data.get("repeat", planner.ONCE)
        if post["to"] not in planner.TARGETS or post["repeat"] not in planner.REPEATS:
            raise Refused("Choose where to post and how often.")
        if status == planner.READY:
            self._check_ready(post["text"], post["items"], planner.when(post).date())
        with self._lock:
            old = self._find(data.get("id"))
            same_day = old and old["date"] == post["date"]
            post["anchor"] = (same_day and old.get("anchor")) or planner.when(post).day
            following, note = None, ""
            if status == planner.POSTED and post["repeat"] != planner.ONCE:
                following, note = self._repeat(post)
                post["repeat"] = planner.ONCE      # the series carries on in the new copy only
            if old:
                post["id"] = old["id"]
                old.update(post)
            else:
                self._store.posts.append(post)
            if following:
                self._store.posts.append(following)
            self._store.save()
        return {"id": post["id"], "next": following["date"] if following else "", "note": note}

    def _repeat(self, post):
        """The next copy of a repeating post; a draft, with the reason, if it cannot be scheduled."""
        day = planner.next_date(post, dt.date.today())
        copy = {**post, "id": planner.new_post("", "")["id"], "date": day.isoformat(),
                "status": planner.READY, "items": list(post["items"])}
        try:
            self._check_ready(copy["text"], copy["items"], day)
        except Refused as exc:
            copy["status"] = planner.DRAFT
            return copy, str(exc)
        return copy, ""

    @api
    def delete_post(self, post_id):
        with self._lock:
            self._store.posts = [p for p in self._store.posts if p["id"] != post_id]
            self._store.save()

    @api
    def fill_week(self):
        with self._lock:
            added = planner.fill_week(self._store.posts, dt.date.today(), self._store.settings["time"])
            if added:
                self._store.save()
        return {"added": len(added)}

    def _final(self, data):
        self._check_ready(data["text"], data.get("items", []), dt.date.today())
        return planner.final_text(data, self._store.settings)

    @api
    def copy_post(self, data):
        set_clipboard(self._final(data))

    @api
    def copy_invite(self):
        set_clipboard(planner.invite_message(self._store.settings))
        return {"has_link": bool(self._store.settings["channel_link"])}

    @api
    def send_to_whatsapp(self, data, where="channel"):
        text = self._final(data)
        community = where == "community"
        settings = self._store.settings
        name = settings["community_name" if community else "channel_name"].strip()
        if not name:
            raise Refused(f"Add your {'community' if community else 'channel'} name in Settings.")
        if community and name.casefold() == settings["channel_name"].strip().casefold():
            raise Refused("The community and the channel have the same name, so the app cannot tell them "
                          "apart. Use 'Copy text' and paste it into the community yourself.")
        set_clipboard(text)
        self._fill_chat(name, text, data.get("image", ""), community)

    def _fill_chat(self, chat, text, media, community=False):
        if self._job["running"]:
            raise Refused("People are being added to a group. Wait for that to finish, or stop it.")
        try:
            self._browser().fill(chat, text, media, *([True] if community else []))
        except whatsapp.WhatsAppError as exc:
            raise Refused(f"{exc}\n\nThe text is on your clipboard, so you can paste it with Ctrl+V.") from exc

    def _browser(self):
        if self._wa is None:
            self._wa = whatsapp.WhatsApp()
        return self._wa

    # ---------- contacts ----------
    @api
    def import_contacts(self, tag, agreed):
        import webview
        patterns = ";".join("*" + e for e in contacts.IMPORT_TYPES)
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN,
                                                 file_types=(f"Contact files ({patterns})",))
        if not chosen:
            return {"cancelled": True}
        with self._lock:
            added, known, rejected = self._contacts.import_file(chosen[0], tag.strip(), bool(agreed))
        return {"added": added, "known": known, "rejected": len(rejected), "skipped": rejected[:300]}

    @api
    def save_phone_contacts(self, ids, prefix):
        """A .vcf of the chosen people, to import on the phone before adding them."""
        import webview
        wanted = set(ids)
        people = [(c["number"], c["name"]) for c in self._contacts.people if c["id"] in wanted]
        if not people:
            raise Refused("Select some contacts first.")
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename="phone_contacts.vcf")
        if not chosen:
            return {"cancelled": True}
        groups.write_vcf(people, chosen if isinstance(chosen, str) else chosen[0], prefix.strip())
        return {"saved": len(people)}

    @api
    def open_folder(self):
        os.makedirs(self._folder, exist_ok=True)
        os.startfile(self._folder)

    @api
    def whatsapp_login(self):
        if self._job["running"]:
            raise Refused("People are being added, so WhatsApp is already open.")
        self._browser().run(lambda page: None)

    @api
    def save_contact(self, data):
        number = groups.normalise(data.get("number", ""))
        if not number:
            raise Refused("Type a 10-digit Indian mobile number.")
        if data.get("status") not in contacts.STATUSES:
            raise Refused("Choose a status.")
        with self._lock:
            person = self._contacts.find(data.get("id"))
            other = self._contacts.by_number(number)
            if other and other is not person:
                raise Refused(f"That number is already listed as {other['name'] or 'an unnamed contact'}.")
            if not person:
                person = contacts.new_contact(number)
                self._contacts.people.append(person)
            person.update(number=number, name=str(data.get("name", "")).strip(),
                          tag=str(data.get("tag", "")).strip(), status=data["status"])
            self._contacts.save()

    @api
    def set_status(self, ids, status):
        if status not in contacts.STATUSES:
            raise Refused("Unknown status.")
        with self._lock:
            return {"changed": self._contacts.set_status(ids, status)}

    @api
    def delete_contacts(self, ids):
        with self._lock:
            self._contacts.delete(ids)

    @api
    def export_contacts(self):
        import webview
        chosen = self._window.create_file_dialog(webview.FileDialog.SAVE, save_filename="contacts.csv")
        if not chosen:
            return {"cancelled": True}
        with self._lock:
            self._contacts.export(chosen if isinstance(chosen, str) else chosen[0])

    # ---------- invites: WhatsApp's own chat link, you press Send ----------
    def _invitee(self, contact_id):
        person = self._contacts.find(contact_id)
        if not person:
            raise Refused("That contact is gone.")
        if person["status"] == contacts.BLOCKED:
            raise Refused("This person asked not to be contacted.")
        return person

    @api
    def invite_text(self, contact_id):
        person = self._invitee(contact_id)
        return {"text": planner.invite_message(self._store.settings,
                                               contacts.greeting_name(person["name"]))}

    @api
    def open_invite(self, contact_id, text):
        person = self._invitee(contact_id)
        if not self._store.settings["channel_link"].strip():
            raise Refused("Add your channel link in Settings first.")
        if not text.strip() or planner.blanks(text):
            raise Refused("Finish the message first.")
        webbrowser.open(f"https://wa.me/{person['number']}?text={urllib.parse.quote(text)}")

    @api
    def mark_invited(self, contact_id):
        with self._lock:
            self._contacts.mark_invited(contact_id)

    # ---------- groups: only people who agreed ----------
    def _plan(self, ids, group, dry_run, split, size, limit):
        """Work out who goes into which group in this run. Returns ([(group, people)], left over)."""
        group = group.strip()
        if not group:
            raise Refused("Type the group name.")
        try:
            size, limit = int(size), int(limit)
        except (TypeError, ValueError) as exc:
            raise Refused("Enter whole numbers.") from exc
        if limit < 1:
            raise Refused("'Most in this run' must be at least 1.")
        if split and not 2 <= size <= MAX_GROUP:
            raise Refused(f"People per group must be from 2 to {MAX_GROUP}.")
        wanted = set(ids)
        agreed = [(c["number"], c["name"]) for c in self._contacts.people
                  if c["id"] in wanted and c["status"] == contacts.AGREED]
        if not agreed:
            raise Refused("None of the chosen people are marked 'Agreed'.")
        if split:
            full = groups.plan_groups(agreed, group, size, self._contacts.report)
        else:
            done = groups.already_done(self._contacts.report, group)
            pending = [p for p in agreed if p[0] not in done]
            full = [(group, pending)] if pending else []
        if not full:
            raise Refused("All of them are already added.")
        room = contacts.ADD_LIMIT if dry_run else contacts.ADD_LIMIT - self._contacts.added_today()
        if room <= 0:
            raise Refused(f"Today's limit of {contacts.ADD_LIMIT} is used up. Continue tomorrow.")
        room = min(room, limit)
        plan = []
        for name, members in full:
            if room > 0:
                plan.append((name, members[:room]))
                room -= len(plan[-1][1])
        total = sum(len(members) for _, members in full)
        return plan, total - sum(len(members) for _, members in plan)

    def _plan_view(self, plan, later):
        return {"groups": [{"name": name, "count": len(members)} for name, members in plan],
                "trying": sum(len(members) for _, members in plan), "later": later}

    @api
    def plan_add(self, ids, group, dry_run, split=False, size=MAX_GROUP, limit=contacts.ADD_LIMIT):
        with self._lock:
            return self._plan_view(*self._plan(ids, group, dry_run, split, size, limit))

    @api
    def add_to_group(self, ids, group, dry_run, split=False, size=MAX_GROUP, limit=contacts.ADD_LIMIT):
        with self._lock:
            if self._job["running"]:
                raise Refused("People are already being added.")
            plan, later = self._plan(ids, group, dry_run, split, size, limit)
            self._job = {"running": True, "log": [], "stop": threading.Event()}
        threading.Thread(target=self._add_job, args=(self._job, plan, bool(dry_run)), daemon=True).start()
        return self._plan_view(plan, later)

    def _add_job(self, job, plan, dry_run):
        def say(*parts):
            job["log"].append(" ".join(str(p) for p in parts))

        def work(page):
            try:
                for number, (group, people) in enumerate(plan):
                    if number and not job["stop"].is_set():
                        say(f"Waiting {GROUP_DELAY} s before the next group...")
                        job["stop"].wait(GROUP_DELAY)
                    if job["stop"].is_set():
                        break
                    say(f"{'Trial run' if dry_run else 'Adding'}: {len(people)} people, group '{group}'.")
                    groups.add_all(page, people, group, self._contacts.report, dry_run=dry_run,
                                   stop=job["stop"], create=True)
            except Exception:
                shot = os.path.join(self._folder, "error.png")
                try:
                    page.screenshot(path=shot)
                    say(f"Screenshot of the problem saved to {shot}")
                except Exception:
                    pass
                raise

        groups.log = say
        try:
            self._browser().run(work)
            say("Stopped." if job["stop"].is_set() else "Finished.")
        except Exception as exc:
            say(f"Stopped: {exc}")
        finally:
            with self._lock:
                for group, people in plan:
                    added = groups.already_done(self._contacts.report, group)
                    for number, _ in people:
                        person = self._contacts.by_number(number)
                        if person and number in added:
                            person["group"] = group
                self._contacts.save()
                job["running"] = False

    @api
    def job_status(self):
        return {"running": self._job["running"], "log": self._job["log"][-200:]}

    @api
    def stop_job(self):
        self._job["stop"].set()

    @api
    def invite_to_group(self, group):
        """Put the channel invite into a group's message box; you press Send."""
        if not self._store.settings["channel_link"].strip():
            raise Refused("Add your channel link in Settings first.")
        if not group.strip():
            raise Refused("Type the group name.")
        # the first paragraph of the invite; the rest is meant for one person
        text = planner.invite_message(self._store.settings, "all").split("\n\n")[0]
        set_clipboard(text)
        self._fill_chat(group.strip(), text, "")

    # ---------- media ----------
    def _dialog(self, multiple):
        import webview
        patterns = ";".join("*" + e for e in library.IMAGE_TYPES + library.VIDEO_TYPES)
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=multiple,
                                                 file_types=(f"Images and videos ({patterns})",))
        return list(chosen or [])

    @api
    def choose_media(self):
        chosen = self._dialog(False)
        path = os.path.normpath(chosen[0]) if chosen else ""
        return {"path": path, "name": os.path.basename(path)}

    @api
    def thumbnail(self, path, size=360):
        """A small data: URL for an image; empty for videos and missing files."""
        if not path.lower().endswith(library.IMAGE_TYPES) or not os.path.exists(path):
            return {"url": ""}
        from PIL import Image
        with Image.open(path) as picture:
            picture.thumbnail((size, size))
            out = io.BytesIO()
            picture.convert("RGBA").save(out, "PNG")
        return {"url": "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")}

    @api
    def item_thumbnail(self, item_id):
        item = self._library.find(item_id)
        return {"url": self.thumbnail(self._library.file_path(item))["url"] if item else ""}

    @api
    def show_file(self, path):
        if not os.path.exists(path):
            raise Refused("That file has moved.")
        subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')

    # ---------- library ----------
    @api
    def add_files(self):
        chosen = self._dialog(True)
        with self._lock:
            return {"added": len(self._library.add_files(chosen))}

    @api
    def attach_file(self):
        chosen = self._dialog(False)
        if not chosen:
            return {"file": ""}
        with self._lock:
            return {"file": self._library.import_file(chosen[0])}

    @api
    def save_item(self, data):
        values = {k: str(data.get(k, "")).strip()
                  for k in ("kind", "title", "details", "link", "code", "expires", "file")}
        values["referral"] = bool(data.get("referral")) or values["kind"] == "Referral code"
        if values["kind"] not in library.KINDS or not values["title"]:
            raise Refused("Give the item a title.")
        if values["expires"]:
            try:
                dt.date.fromisoformat(values["expires"])
            except ValueError as exc:
                raise Refused("The 'valid till' date is not a date.") from exc
        if values["file"] != os.path.basename(values["file"]):
            raise Refused("Attach the file with the Attach button.")
        with self._lock:
            item = self._library.find(data.get("id"))
            if not item:
                item = library.new_item()
                self._library.items.append(item)
            item.update(values)
            self._library.save()
        return {"id": item["id"]}

    @api
    def delete_item(self, item_id):
        with self._lock:
            item = self._library.find(item_id)
            if item:
                self._library.remove(item)

    @api
    def item_path(self, item_id):
        item = self._library.find(item_id)
        return {"path": self._library.file_path(item) if item else ""}

    # ---------- AI ----------
    @api
    def write_draft(self, item_ids, category, language, brief):
        with self._lock:
            today = dt.date.today()
            usable = [i for i in self._library.items if not library.expired(i, today)]
            chosen = [i for i in usable if i["id"] in item_ids and i["kind"] != "Business info"]
            if not chosen and not brief.strip():
                raise Refused("Choose library items or say what the post is about.")
            items = chosen + [i for i in usable if i["kind"] == "Business info"]
            settings = dict(self._store.settings)
        provider = settings["provider"]
        model = settings["claude_model" if provider == "Claude" else "gemini_model"]
        paths = [p for p in (self._library.file_path(i) for i in items)
                 if p.lower().endswith(library.IMAGE_TYPES)]
        text = ai.generate(provider, model, keys.load(self._folder).get(provider, ""),
                           ai.build_request(items, category, language, brief), paths)
        media = next((self._library.file_path(i) for i in items if i["file"]), "")
        return {"text": text, "items": [i["id"] for i in items],
                "referral": any(i["referral"] for i in items),
                "image": media, "media_name": os.path.basename(media),
                "warnings": library.check_draft(text, items, [settings["channel_link"]])}

    # ---------- updates ----------
    @api
    def check_update(self):
        found = updater.check()
        return {"update": {"version": found["version"], "notes": found["notes"]} if found else None}

    @api
    def install_update(self):
        if self._job["running"]:
            raise Refused("People are being added. Wait for that to finish, or stop it, then update.")
        found = updater.check()
        if not found:
            raise Refused("You already have the latest version.")
        updater.install(updater.download(found))
        threading.Timer(1.0, self._quit).start()      # let the page get its answer first

    def _quit(self):
        if self._wa:
            self._wa.close()
        self._window.confirm_close = False
        self._window.destroy()

    # ---------- settings ----------
    @api
    def save_settings(self, values, new_keys):
        clean = {k: str(values.get(k, v)).strip() for k, v in self._store.settings.items()}
        try:
            dt.datetime.strptime(clean["time"], "%H:%M")
        except ValueError as exc:
            raise Refused("Choose the usual posting time.") from exc
        if clean["provider"] not in ai.PROVIDERS:
            raise Refused("Choose Claude or Gemini.")
        with self._lock:
            self._store.settings.update(clean)
            self._store.save()
        entered = {n: str(k).strip() for n, k in new_keys.items() if n in ai.PROVIDERS and str(k).strip()}
        if entered:
            keys.save(self._folder, {**keys.load(self._folder), **entered})

    @api
    def forget_keys(self):
        keys.save(self._folder, {})
