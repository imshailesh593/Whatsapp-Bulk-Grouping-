"""Window app for adding students to a WhatsApp group."""
import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from playwright.sync_api import Error as PWError
from playwright.sync_api import sync_playwright

import add_to_group as core

DATA = Path.home() / "Documents" / "WhatsApp Group Adder"
REPORT = DATA / "report.csv"
BATCH, DELAY = 5, 60
TICK, UNTICK = "☑", "☐"


class Browser(threading.Thread):
    """Owns the browser. Playwright must be used from a single thread."""

    def __init__(self, events, stop):
        super().__init__(daemon=True)
        self.jobs = queue.Queue()
        self.events = events
        self.stop = stop

    def run(self):
        with sync_playwright() as p:
            context = page = None
            while True:
                job = self.jobs.get()
                if job is None:
                    break
                try:
                    if page is None or page.is_closed():
                        if context:
                            context.close()
                        core.PROFILE.mkdir(parents=True, exist_ok=True)
                        context = core.open_browser(p, "auto")
                        page = context.pages[0] if context.pages else context.new_page()
                        page.set_default_timeout(60_000)
                        page.goto("https://web.whatsapp.com/")
                    core.log("Waiting for WhatsApp Web. Scan the QR code if asked...")
                    page.locator(core.SEL["logged_in"]).wait_for(timeout=300_000)
                    core.log("WhatsApp is logged in.")
                    if job != "login":
                        plan, dry_run, create = job
                        for i, (group, students) in enumerate(plan):
                            if i and not self.stop.is_set():
                                core.log(f"Waiting {DELAY} s before the next group...")
                                self.stop.wait(DELAY)
                            if self.stop.is_set():
                                break
                            core.log(f"Group '{group}': {len(students)} students")
                            core.add_all(page, students, group, REPORT, BATCH, DELAY, dry_run,
                                         self.stop, create)
                        core.log("Stopped." if self.stop.is_set() else "Finished.")
                except (PWError, SystemExit, OSError) as e:
                    core.log("Stopped: " + (str(e).splitlines() or ["unknown error"])[0])
                    if page and not page.is_closed():
                        try:
                            page.screenshot(path=str(DATA / "error.png"))
                            core.log(f"Screenshot saved to {DATA / 'error.png'}")
                        except (PWError, OSError):
                            pass
                    else:
                        context = page = None
                self.events.put(("idle", None))
            if context:
                context.close()


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("WhatsApp Group Adder")
        self.geometry("760x640")
        self.minsize(640, 520)
        DATA.mkdir(parents=True, exist_ok=True)
        self.students = []
        self.shown_before = []  # every row in the list, including filtered-out ones
        self.ticked = set()
        self.events = queue.Queue()
        self.stop = threading.Event()
        core.log = lambda text: self.events.put(("log", text))
        self.worker = Browser(self.events, self.stop)
        self.worker.start()
        self._build()
        self.after(150, self._poll)

    def _build(self):
        pad = {"padx": 10, "pady": 4}

        top = ttk.Frame(self)
        top.pack(fill="x", **pad)
        self.login_btn = ttk.Button(top, text="1. Log in to WhatsApp", command=self.login)
        self.login_btn.pack(side="left")
        ttk.Button(top, text="2. Load contacts file...", command=self.load).pack(side="left", padx=8)
        ttk.Button(top, text="Save phone contacts (.vcf)...", command=self.save_vcf).pack(side="left")

        bar = ttk.Frame(self)
        bar.pack(fill="x", **pad)
        ttk.Label(bar, text="3. Tick students").pack(side="left")
        ttk.Button(bar, text="Select shown", command=lambda: self.select(True)).pack(side="left", padx=8)
        ttk.Button(bar, text="Clear", command=lambda: self.select(False)).pack(side="left")
        self.count = ttk.Label(bar, text="No file loaded")
        self.count.pack(side="right")

        find = ttk.Frame(self)
        find.pack(fill="x", **pad)
        ttk.Label(find, text="Show names containing").pack(side="left")
        self.filter = tk.StringVar()
        self.filter.trace_add("write", lambda *_: self.apply_filter())
        ttk.Entry(find, textvariable=self.filter).pack(side="left", fill="x", expand=True, padx=8)

        mid = ttk.Frame(self)
        mid.pack(fill="both", expand=True, **pad)
        self.tree = ttk.Treeview(mid, columns=("tick", "name", "number"), show="headings", height=12)
        for col, title, width in (("tick", "", 40), ("name", "Name", 360), ("number", "Mobile number", 200)):
            self.tree.heading(col, text=title)
            self.tree.column(col, width=width, stretch=col != "tick")
        scroll = ttk.Scrollbar(mid, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.tree.bind("<Button-1>", self.on_click)
        self.tree.bind("<space>", lambda e: [self.toggle(i) for i in self.tree.selection()])

        form = ttk.Frame(self)
        form.pack(fill="x", **pad)
        ttk.Label(form, text="4. Group name").pack(side="left")
        self.group = tk.StringVar()
        ttk.Entry(form, textvariable=self.group).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Label(form, text="Max per run").pack(side="left")
        self.limit = tk.StringVar(value="30")
        ttk.Spinbox(form, from_=1, to=200, textvariable=self.limit, width=5).pack(side="left", padx=4)

        split = ttk.Frame(self)
        split.pack(fill="x", **pad)
        self.split = tk.BooleanVar(value=False)
        ttk.Checkbutton(split, text="Split into numbered groups (Name 1, Name 2...) and create missing ones",
                        variable=self.split).pack(side="left")
        self.size = tk.StringVar(value="1000")
        ttk.Spinbox(split, from_=2, to=1023, textvariable=self.size, width=6).pack(side="right")
        ttk.Label(split, text="Students per group").pack(side="right", padx=4)

        act = ttk.Frame(self)
        act.pack(fill="x", **pad)
        self.dry = tk.BooleanVar(value=True)
        ttk.Checkbutton(act, text="Trial run (search only, add nobody)", variable=self.dry).pack(side="left")
        self.stop_btn = ttk.Button(act, text="Stop", command=self.request_stop, state="disabled")
        self.stop_btn.pack(side="right")
        self.add_btn = ttk.Button(act, text="5. Add to group", command=self.add)
        self.add_btn.pack(side="right", padx=8)
        ttk.Button(act, text="Open reports folder", command=lambda: os.startfile(DATA)).pack(side="right")

        self.logbox = tk.Text(self, height=9, state="disabled", wrap="word")
        self.logbox.pack(fill="both", padx=10, pady=(4, 10))

    # contacts list
    def load(self):
        path = filedialog.askopenfilename(
            filetypes=[("Contacts", "*.xlsx *.xlsm *.csv *.txt *.vcf"), ("All files", "*.*")])
        if path:
            self.load_file(Path(path))

    def load_file(self, path):
        try:
            students, rejected = core.load_students(path)
        except Exception as e:  # any unreadable or damaged file
            messagebox.showerror("Could not read the file", str(e))
            return
        self.students = students
        self.ticked = set()
        self.tree.delete(*[n for n, _ in self.shown_before])
        self.shown_before = students
        for number, name in students:
            self.tree.insert("", "end", iid=number, values=(UNTICK, name, "+" + number))
        self.filter.set("")
        self.update_count()
        self.write(f"Loaded {len(students)} numbers from {path.name}; {len(rejected)} rows skipped.")
        for reason in rejected:
            self.write("  " + reason)

    def on_click(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.toggle(row)

    def toggle(self, number, value=None):
        value = number not in self.ticked if value is None else value
        (self.ticked.add if value else self.ticked.discard)(number)
        self.tree.set(number, "tick", TICK if value else UNTICK)
        self.update_count()

    def matches(self, name):
        return self.filter.get().strip().casefold() in name.casefold()

    def apply_filter(self):
        position = 0
        for number, name in self.students:
            if self.matches(name):
                self.tree.move(number, "", position)
                position += 1
            else:
                self.tree.detach(number)
        self.update_count()

    def select(self, value):
        """Tick the rows on show, or untick everything."""
        for number, name in self.students:
            if not value or self.matches(name):
                self.toggle(number, value)

    def update_count(self):
        text = f"{len(self.ticked)} of {len(self.students)} selected"
        hidden = sum(1 for n, name in self.students if n in self.ticked and not self.matches(name))
        if hidden:
            text += f" ({hidden} hidden by the filter)"
        self.count.config(text=text)

    def selected(self):
        return [s for s in self.students if s[0] in self.ticked]

    def save_vcf(self):
        students = self.selected()
        if not students:
            messagebox.showinfo("Nothing selected", "Load a file and tick students first.")
            return
        path = filedialog.asksaveasfilename(defaultextension=".vcf", initialfile="students.vcf",
                                            filetypes=[("Contacts", "*.vcf")])
        if path:
            core.write_vcf(students, path, "Student")
            self.write(f"Saved {len(students)} contacts to {path}. Import it on the phone.")

    # browser actions
    def busy(self, on):
        for button in (self.login_btn, self.add_btn):
            button.config(state="disabled" if on else "normal")
        self.stop_btn.config(state="normal" if on else "disabled")

    def login(self):
        self.busy(True)
        self.worker.jobs.put("login")

    def add(self):
        group = self.group.get().strip()
        students = self.selected()
        if not group or not students:
            messagebox.showinfo("Missing details", "Tick at least one student and enter the group name.")
            return
        try:
            limit = max(1, int(self.limit.get()))
            size = int(self.size.get())
        except ValueError:
            messagebox.showinfo("Check the numbers", "Enter whole numbers.")
            return
        split = self.split.get()
        # WhatsApp allows 1024 members, and you are one of them.
        if split and not 2 <= size <= 1023:
            messagebox.showinfo("Students per group", "Enter a number from 2 to 1023.")
            return
        try:
            if split:
                full = core.plan_groups(students, group, size, REPORT)
            else:
                done = core.already_done(REPORT, group)
                pending = [s for s in students if s[0] not in done]
                full = [(group, pending)] if pending else []
        except OSError:
            messagebox.showerror("Report is in use", f"Close {REPORT} and try again.")
            return
        # apply "Max per run" across all the groups
        plan, room = [], limit
        for name, members in full:
            if room > 0:
                plan.append((name, members[:room]))
                room -= len(plan[-1][1])
        if not plan:
            messagebox.showinfo("Nothing to do", "The report shows all of these are already added.")
            return
        total = sum(len(members) for _, members in full)
        now = sum(len(members) for _, members in plan)
        summary = "\n".join(f"{name}: {len(members)} students" for name, members in plan)
        dry = self.dry.get()
        if not dry and not messagebox.askyesno("Confirm", f"Add in this run:\n\n{summary}"):
            return
        if split:
            self.write(f"{total} students need {len(full)} group(s). This run:\n{summary}")
        if total > now:
            self.write(f"{total - now} left for a later run.")
        self.stop.clear()
        self.busy(True)
        self.worker.jobs.put((plan, dry, split))

    def request_stop(self):
        self.stop.set()
        self.write("Will stop after the current batch.")

    # log
    def write(self, text):
        self.logbox.config(state="normal")
        self.logbox.insert("end", text + "\n")
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def _poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "log":
                self.write(value)
            else:
                self.busy(False)
        if not self.worker.is_alive():
            self.write("The browser engine stopped. Please restart the app.")
            return
        self.after(150, self._poll)


def selftest():
    """Check that a built .exe can drive the installed browser."""
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        browser.new_page().set_content("ok")
        browser.close()


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        App().mainloop()
