"""The content library: offers, codes, links, flyers and videos that posts are written from."""
import datetime as dt
import json
import os
import re
import shutil
import uuid

KINDS = ["Offer", "Referral code", "Link", "Image or flyer", "Video", "Business info"]
IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp")
VIDEO_TYPES = (".mp4", ".mov", ".3gp", ".mkv", ".avi", ".webm")

URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'()\[\]*]+", re.I)
FIGURE = re.compile(r"(?:₹|\$|Rs\.?\s?)\s?\d[\d,.]*|\d[\d,.]*\s?%")


def new_item(kind="Offer", title="", details="", link="", code="", expires="", referral=False, file=""):
    return {"id": uuid.uuid4().hex, "kind": kind, "title": title, "details": details, "link": link,
            "code": code, "expires": expires, "referral": referral, "file": file}


def expired(item, day):
    """True if the item's last valid date is before `day`."""
    return bool(item["expires"]) and dt.date.fromisoformat(item["expires"]) < day


class Library:
    def __init__(self, folder):
        self.folder = os.path.join(folder, "library")
        self.path = os.path.join(folder, "library.json")
        self.items = []
        if os.path.exists(self.path):
            # a damaged file raises here, so it is never silently overwritten
            with open(self.path, encoding="utf-8") as f:
                self.items = json.load(f)["items"]

    def save(self):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"items": self.items}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def find(self, item_id):
        return next((i for i in self.items if i["id"] == item_id), None)

    def file_path(self, item):
        return os.path.join(self.folder, item["file"]) if item["file"] else ""

    def import_file(self, source):
        """Copy a media file into the library and return its name there."""
        os.makedirs(self.folder, exist_ok=True)
        stem, ext = os.path.splitext(os.path.basename(source))
        name, number = stem + ext, 2
        while os.path.exists(os.path.join(self.folder, name)):
            name, number = f"{stem} ({number}){ext}", number + 1
        shutil.copy2(source, os.path.join(self.folder, name))
        return name

    def add_files(self, paths):
        """One library item per image or video; other file types are skipped."""
        added = []
        for path in paths:
            stem, ext = os.path.splitext(os.path.basename(path))
            if ext.lower() in IMAGE_TYPES:
                kind = "Image or flyer"
            elif ext.lower() in VIDEO_TYPES:
                kind = "Video"
            else:
                continue
            added.append(new_item(kind, title=stem, file=self.import_file(path)))
        self.items.extend(added)
        if added:
            self.save()
        return added

    def remove(self, item):
        self.items.remove(item)
        self.save()
        if item["file"] and not any(i["file"] == item["file"] for i in self.items):
            try:
                os.remove(self.file_path(item))
            except FileNotFoundError:
                pass

    def expired_titles(self, ids, day):
        found = (self.find(i) for i in ids)
        return [i["title"] for i in found if i and expired(i, day)]


def check_draft(text, items, extra_links=()):
    """Things in a generated draft that the typed library text does not back up."""
    typed = " ".join(f"{i['title']} {i['details']} {i['link']} {i['code']}" for i in items)
    allowed = {u.rstrip(".,;:!?/").lower() for u in URL.findall(typed + " " + " ".join(extra_links))}
    allowed |= {i["link"].strip().rstrip("/").lower() for i in items if i["link"].strip()}
    warnings = [f"Link not in your library: {u.rstrip('.,;:!?')}" for u in URL.findall(text)
                if u.rstrip(".,;:!?/").lower() not in allowed]
    plain = re.sub(r"[\s,]", "", typed)
    figures = [f for f in FIGURE.findall(text) if re.sub(r"[\s,]|Rs\.?|₹|\$", "", f).rstrip(".")
               not in plain]
    if figures:
        warnings.append("Check these against the flyer or the offer page: " + ", ".join(figures))
    warnings += [f"The code {i['code']} for '{i['title']}' is not in the post."
                 for i in items if i["code"].strip() and i["code"].strip() not in text]
    return warnings
