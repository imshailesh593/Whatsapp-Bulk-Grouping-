"""Add students' mobile numbers to a WhatsApp group through WhatsApp Web.

    python add_to_group.py students.xlsx --vcf students.vcf        (contacts file for the phone)
    python add_to_group.py students.xlsx --group "Batch A" --dry-run
    python add_to_group.py students.xlsx --group "Batch A"
"""
import argparse
import csv
import os
import quopri
import random
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Error as PWError
from playwright.sync_api import sync_playwright

# WhatsApp Web changes its page now and then. If the tool stops finding
# something, this is the place to fix it.
SEL = {
    "logged_in": "#pane-side",
    "chat_search": '#side [contenteditable="true"], #side input',
    "group_header": "#main header",
    "add_member": re.compile(r"^add members?$", re.I),
    "dialog": 'div[role="dialog"]',
    "dialog_search": '[contenteditable="true"], input, textarea',
    "result": '[role="listitem"], [role="checkbox"]',
    "already": re.compile(r"already (added|in|a member)", re.I),
    "confirm": '[aria-label="Confirm"], span[data-icon="checkmark-medium"]',
    # creating a group
    "new_chat": re.compile(r"^new chat$", re.I),
    "new_group": re.compile(r"^new group$", re.I),
    "picker_title": re.compile(r"add group members", re.I),
    "picker_search": '[placeholder*="earch"], [aria-label*="earch"]',
    "next": '[aria-label="Next"], span[data-icon="arrow-forward"]',
    "subject": '[aria-label*="roup subject" i], [aria-label*="roup name" i], '
               '[title*="roup subject" i], [placeholder*="roup name" i]',
    "create": '[aria-label="Create group"], span[data-icon="checkmark-medium"]',
}

PROFILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WhatsAppGroupAdder" / "profile"
REPORT_FIELDS = ["time", "group", "number", "name", "status"]
DONE = {"added", "already_member"}

log = print  # the window app replaces this


def normalise(value, country="91"):
    """Return the number as country code + 10 digits, or None if it is not a mobile number."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value or "").strip()
    if not re.fullmatch(r"\+?[\d\s\-().]+", text):
        return None
    digits = re.sub(r"\D", "", text)
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and not text.startswith("+"):
        digits = country + digits
    if len(digits) != len(country) + 10 or not digits.startswith(country):
        return None
    if country == "91" and digits[2] not in "6789":
        return None
    return digits


def read_rows(path):
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        return [list(r) for r in load_workbook(path, read_only=True, data_only=True).active.values]
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


def load_vcf(path, country="91"):
    """Read a .vcf export. One number per contact, mobile numbers first."""
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if "QUOTED-PRINTABLE" in text:
        text = re.sub(r"=\n(?=[=\w])", "", text)  # join soft line breaks
    text = re.sub(r"\n[ \t]", "", text)  # join folded lines

    students, rejected, seen = [], [], set()
    name, phones = "", []
    for line in text.splitlines():
        key, _, value = line.partition(":")
        params = key.upper().split(";")
        field = params[0].split(".")[-1]  # "item1.TEL" -> "TEL"
        if field == "BEGIN":
            name, phones = "", []
        elif field == "FN":
            if "ENCODING=QUOTED-PRINTABLE" in params:
                value = quopri.decodestring(value).decode("utf-8", errors="replace")
            name = re.sub(r"\\(.)", r"\1", value).strip()
        elif field == "TEL":
            mobile = any(t in part for part in params[1:] for t in ("CELL", "IPHONE", "MOBILE"))
            phones.append((not mobile, len(phones), value.replace("tel:", "").replace("\xa0", " ")))
        elif field == "END":
            number = next((n for n in (normalise(v, country) for *_, v in sorted(phones)) if n), None)
            if not number:
                rejected.append(f"{name or 'unnamed contact'}: no valid mobile number")
            elif number not in seen:
                seen.add(number)
                students.append((number, name))
    return students, rejected


def load_students(path, country="91"):
    """Return ([(number, name)], [rejected row descriptions])."""
    if path.suffix.lower() == ".vcf":
        return load_vcf(path, country)
    rows = read_rows(path)
    if not rows:
        return [], []
    header = [str(c or "").strip().lower() for c in rows[0]]
    phone_col = next((i for i, h in enumerate(header)
                      if re.search(r"mobile|phone|whatsapp|contact|number", h) and "name" not in h), None)
    name_col = next((i for i, h in enumerate(header) if "name" in h), None)
    has_header = phone_col is not None or name_col is not None

    students, rejected, seen = [], [], set()
    for line, row in enumerate(rows[has_header:], start=1 + has_header):
        if not any(str(c or "").strip() for c in row):
            continue
        if phone_col is not None:
            cells = row[phone_col:phone_col + 1]
        else:
            cells = row
        number = next((n for n in (normalise(c, country) for c in cells) if n), None)
        if not number:
            rejected.append(f"row {line}: no valid mobile number")
            continue
        if number in seen:
            continue
        seen.add(number)
        name = str(row[name_col] or "").strip() if name_col is not None and name_col < len(row) else ""
        students.append((number, name))
    return students, rejected


def write_vcf(students, path, prefix):
    with open(path, "w", encoding="utf-8", newline="") as f:
        for number, name in students:
            full = f"{prefix} {name or number[-10:]}".strip()
            full = full.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            f.write(f"BEGIN:VCARD\r\nVERSION:3.0\r\nN:;{full};;;\r\nFN:{full}\r\n"
                    f"TEL;TYPE=CELL:+{number}\r\nEND:VCARD\r\n")


def already_done(report, group):
    if not report.exists():
        return set()
    with open(report, newline="", encoding="utf-8") as f:
        return {r["number"] for r in csv.DictReader(f) if r["group"] == group and r["status"] in DONE}


def record(report, group, number, name, status):
    new = not report.exists()
    with open(report, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, REPORT_FIELDS)
        if new:
            w.writeheader()
        w.writerow({"time": datetime.now().isoformat(timespec="seconds"), "group": group,
                    "number": number, "name": name, "status": status})
    log(f"  +{number}  {name:<25} {status}")


def pause(low=1.5, high=3.5):
    time.sleep(random.uniform(low, high))


def open_browser(p, choice):
    channels = {"auto": ["chrome", "msedge"], "chrome": ["chrome"], "edge": ["msedge"]}[choice]
    error = None
    for channel in channels:
        try:
            return p.chromium.launch_persistent_context(
                str(PROFILE), channel=channel, headless=False, viewport=None, locale="en-US")
        except PWError as e:
            error = e
    raise SystemExit(f"Could not start Chrome or Edge: {error}")


def plan_groups(students, base, size, report):
    """Split students into groups "base 1", "base 2"... of at most `size` students.

    Students the report already shows in one of these groups are skipped and
    count towards that group's size. Returns [(group name, [students])].
    """
    pattern = re.compile(re.escape(base) + r" ([1-9]\d*)")
    members = {}
    if report.exists():
        with open(report, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                match = pattern.fullmatch(row["group"])
                if match and row["status"] in DONE:
                    members.setdefault(int(match[1]), set()).add(row["number"])
    done = set().union(*members.values())
    pending = [s for s in students if s[0] not in done]
    plan, k = [], 1
    while pending:
        room = size - len(members.get(k, ()))
        if room > 0:
            plan.append((f"{base} {k}", pending[:room]))
            pending = pending[room:]
        k += 1
    return plan


def has_members(report, group):
    return bool(already_done(report, group))


def open_group(page, group):
    box = page.locator(SEL["chat_search"]).first
    box.click()
    box.fill(group)
    pause()
    # Exact title only, so numbers never go into a similarly named group.
    page.locator("#pane-side").get_by_title(group, exact=True).first.click()
    page.locator(SEL["group_header"]).get_by_text(group, exact=True).first.wait_for()
    page.locator(SEL["group_header"]).get_by_text(group, exact=True).first.click()


def open_add_dialog(page):
    page.get_by_role("button", name=SEL["add_member"]).or_(
        page.get_by_text(SEL["add_member"])).first.click()
    dialog = page.locator(SEL["dialog"]).last
    dialog.locator(SEL["dialog_search"]).first.wait_for()
    return dialog


def close_dialog(page):
    for _ in range(3):
        if not page.locator(SEL["dialog"]).count():
            return
        page.keyboard.press("Escape")
        pause(0.5, 1)


def search(dialog, number):
    """Search one number. Return (status, result row)."""
    box = dialog.locator(SEL["dialog_search"]).first
    box.fill("")
    pause(1, 1.5)
    box.fill(number[-10:])
    pause(2.5, 4)
    results = dialog.locator(SEL["result"])
    count = results.count()
    if count == 0:
        return "not_found", None
    if count > 1:
        return "several_matches", None
    row = results.first
    if SEL["already"].search(row.inner_text()):
        return "already_member", row
    return "found", row


def select_students(panel, batch, group, report, dry_run):
    """Search each number in a member picker and tick the ones found."""
    selected = []
    for number, name in batch:
        status, row = search(panel, number)
        if status == "found":
            if dry_run:
                record(report, group, number, name, "dry_run_found")
            else:
                row.click()
                selected.append((number, name))
        else:
            record(report, group, number, name, status)
        pause()
    return selected


def verify(page, selected, group, report):
    """Check who really got in: privacy settings can silently block an add."""
    dialog = open_add_dialog(page)
    for number, name in selected:
        status, _ = search(dialog, number)
        record(report, group, number, name,
               "added" if status == "already_member" else "not_confirmed_check_group")
    close_dialog(page)


def add_batch(page, batch, group, report, dry_run):
    dialog = open_add_dialog(page)
    selected = select_students(dialog, batch, group, report, dry_run)
    if not selected:
        close_dialog(page)
        return

    dialog.locator(SEL["confirm"]).first.click()
    pause()
    popup = page.locator(SEL["dialog"]).get_by_role("button", name=SEL["add_member"])
    if popup.count():
        popup.last.click()
    pause(5, 8)
    close_dialog(page)
    verify(page, selected, group, report)


def reset(page):
    """Close any open dialog or side panel."""
    for _ in range(3):
        page.keyboard.press("Escape")
        pause(0.3, 0.6)


def group_exists(page, group):
    box = page.locator(SEL["chat_search"]).first
    box.click()
    box.fill(group)
    pause(5, 7)  # give a slow search time, so a group is not created twice
    found = page.locator("#pane-side").get_by_title(group, exact=True).count() > 0
    box.fill("")
    return found


def create_group(page, batch, group, report, dry_run):
    """Create `group` with the students of one batch. Return True if it was created."""
    page.get_by_role("button", name=SEL["new_chat"]).or_(
        page.get_by_title(SEL["new_chat"])).first.click()
    page.get_by_text(SEL["new_group"]).first.click()
    panel = (page.locator("div")
             .filter(has=page.get_by_text(SEL["picker_title"]))
             .filter(has=page.locator(SEL["picker_search"]))
             .last)
    panel.wait_for()
    # search() types into the picker's search box
    selected = select_students(panel, batch, group, report, dry_run)
    if not selected:
        reset(page)
        return False
    page.locator(SEL["next"]).first.click()
    subject = page.locator(SEL["subject"]).first
    subject.click()
    subject.fill(group)
    pause()
    page.locator(SEL["create"]).first.click()
    header = page.locator(SEL["group_header"]).get_by_text(group, exact=True).first
    header.wait_for()
    log(f"Created group '{group}'.")
    pause(4, 6)
    header.click()
    verify(page, selected, group, report)
    return True


def add_all(page, students, group, report, batch=5, delay=60, dry_run=False, stop=None,
            create=False):
    """Add students to a group in batches. `stop` is a threading.Event.

    With `create`, a group that does not exist yet is made from the first batch.
    """
    stop = stop or threading.Event()
    reset(page)
    exists = True
    # A group with members in the report is never created again.
    if create and not has_members(report, group):
        exists = group_exists(page, group)
    if exists:
        open_group(page, group)
    for start in range(0, len(students), batch):
        if stop.is_set():
            break
        chunk = students[start:start + batch]
        if exists:
            add_batch(page, chunk, group, report, dry_run)
        elif create_group(page, chunk, group, report, dry_run):
            exists = True
        elif dry_run:
            log(f"Trial run: '{group}' does not exist yet and would be created.")
        if start + batch < len(students) and not stop.is_set():
            wait = random.uniform(delay, delay * 1.5)
            log(f"Waiting {wait:.0f} s before the next batch...")
            stop.wait(wait)


def run(args, students):
    PROFILE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        context = open_browser(p, args.browser)
        page = context.pages[0] if context.pages else context.new_page()
        page.set_default_timeout(60_000)
        try:
            page.goto("https://web.whatsapp.com/")
            print("Waiting for WhatsApp Web. Scan the QR code if asked...")
            page.locator(SEL["logged_in"]).wait_for(timeout=300_000)
            add_all(page, students, args.group, args.report, args.batch, args.delay, args.dry_run)
        except PWError as e:
            shot = args.report.with_name("error.png")
            page.screenshot(path=str(shot))
            raise SystemExit(f"Stopped: {str(e).splitlines()[0]}\nScreenshot saved to {shot}")
        finally:
            context.close()


def main():
    ap = argparse.ArgumentParser(description="Add students to a WhatsApp group.")
    ap.add_argument("file", type=Path, help="Excel, CSV or text file with mobile numbers")
    ap.add_argument("--group", help="exact group name")
    ap.add_argument("--vcf", type=Path, help="only write a contacts file, then exit")
    ap.add_argument("--prefix", default="Student", help="prefix for contact names in the .vcf")
    ap.add_argument("--country", default="91")
    ap.add_argument("--limit", type=int, default=30, help="most numbers to try in one run")
    ap.add_argument("--batch", type=int, default=5)
    ap.add_argument("--delay", type=float, default=60, help="seconds between batches")
    ap.add_argument("--dry-run", action="store_true", help="search only, add nobody")
    ap.add_argument("--browser", choices=["auto", "chrome", "edge"], default="auto")
    ap.add_argument("--report", type=Path, default=Path("report.csv"))
    args = ap.parse_args()
    if args.batch < 1 or args.limit < 1:
        ap.error("--batch and --limit must be at least 1")

    students, rejected = load_students(args.file, args.country)
    print(f"{len(students)} valid numbers, {len(rejected)} rows skipped")
    for reason in rejected:
        print("  " + reason)

    if args.vcf:
        write_vcf(students, args.vcf, args.prefix)
        print(f"Wrote {args.vcf}. Import it on the phone, then let WhatsApp sync.")
        return
    if not args.group:
        ap.error("--group is required")

    done = already_done(args.report, args.group)
    pending = [s for s in students if s[0] not in done]
    todo = pending[:args.limit]
    print(f"{len(students) - len(pending)} already in the group per the report; "
          f"trying {len(todo)} now, {len(pending) - len(todo)} left for later")
    if todo:
        run(args, todo)
        print(f"Report: {args.report.resolve()}")


if __name__ == "__main__":
    sys.exit(main())
