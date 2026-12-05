"""Contact list: who agreed to join, who was sent the invite, and which group they are in."""
import csv
import datetime as dt
import json
import os
import re
import uuid
from pathlib import Path

import groups

NEW, AGREED, BLOCKED = "New", "Agreed", "Do not contact"
STATUSES = [NEW, AGREED, BLOCKED]
IMPORT_TYPES = (".xlsx", ".xlsm", ".csv", ".txt", ".vcf")
ADD_LIMIT = 30      # most people added to groups in one day
INVITE_LIMIT = 30   # one-by-one invites a day before the app warns


def new_contact(number, name="", tag="", status=NEW):
    return {"id": uuid.uuid4().hex, "number": number, "name": name, "tag": tag,
            "status": status, "invited_on": "", "group": ""}


def greeting_name(name):
    """The name to greet someone by, without labels like 'client' saved next to it."""
    cleaned = re.sub(r"[(\[\-]*\s*\bclients?\b\s*[)\]]*", " ", name, flags=re.I)
    return " ".join(cleaned.split()) or "there"


class Contacts:
    def __init__(self, folder):
        self.folder = folder
        self.path = os.path.join(folder, "contacts.json")
        self.report = Path(folder) / "group_report.csv"
        self.people = []
        if os.path.exists(self.path):
            # a damaged file raises here, so it is never silently overwritten
            with open(self.path, encoding="utf-8") as f:
                self.people = json.load(f)["contacts"]

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"contacts": self.people}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def find(self, contact_id):
        return next((c for c in self.people if c["id"] == contact_id), None)

    def by_number(self, number):
        return next((c for c in self.people if c["number"] == number), None)

    def import_file(self, path, tag="", agreed=False):
        """Add new numbers from a file. "Do not contact" is never overridden by an import."""
        found, rejected = groups.load_students(Path(path))
        known = {c["number"]: c for c in self.people}
        added = 0
        for number, name in found:
            person = known.get(number)
            if person:
                person["name"] = person["name"] or name
                person["tag"] = person["tag"] or tag
                if agreed and person["status"] == NEW:
                    person["status"] = AGREED
            else:
                known[number] = person = new_contact(number, name, tag, AGREED if agreed else NEW)
                self.people.append(person)
                added += 1
        self.save()
        return added, len(found) - added, rejected

    def set_status(self, ids, status):
        wanted = set(ids)
        changed = 0
        for person in self.people:
            if person["id"] not in wanted:
                continue
            # someone who asked not to be contacted is only changed one at a time, on purpose
            if person["status"] == BLOCKED and len(wanted) > 1:
                continue
            person["status"] = status
            changed += 1
        self.save()
        return changed

    def mark_invited(self, contact_id):
        person = self.find(contact_id)
        if person:
            person["invited_on"] = dt.date.today().isoformat()
            self.save()

    def delete(self, ids):
        wanted = set(ids)
        self.people = [c for c in self.people if c["id"] not in wanted]
        self.save()

    def invited_today(self):
        today = dt.date.today().isoformat()
        return sum(c["invited_on"] == today for c in self.people)

    def added_today(self):
        if not self.report.exists():
            return 0
        today = dt.date.today().isoformat()
        with open(self.report, newline="", encoding="utf-8") as f:
            return len({r["number"] for r in csv.DictReader(f) if r["time"].startswith(today)
                        and r["status"] in ("added", "not_confirmed_check_group")})

    def export(self, path):
        def safe(value):      # stop Excel treating a contact name as a formula
            return "'" + value if value[:1] in ("=", "+", "-", "@") else value

        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            out = csv.writer(f)
            out.writerow(["Name", "Mobile Number", "List", "Status", "Invited on", "Group"])
            for c in self.people:
                out.writerow([safe(c["name"]), c["number"], safe(c["tag"]), c["status"],
                              c["invited_on"], safe(c["group"])])
