"""Content calendar logic for Maveric Pulse. No GUI and no sending: you post yourself."""
import calendar
import datetime as dt
import json
import os
import re
import uuid

DRAFT, READY, POSTED = "Draft", "Ready", "Posted"
ONCE, DAILY, WEEKLY, MONTHLY = "Does not repeat", "Every day", "Every week", "Every month"
REPEATS = [ONCE, DAILY, WEEKLY, MONTHLY]
CHANNEL, COMMUNITY, BOTH = "Channel", "Community", "Channel and community"
TARGETS = [CHANNEL, COMMUNITY, BOTH]

# weekday (Monday = 0) -> (category, starter text with [blanks] to fill in)
WEEKLY_PLAN = {
    0: ("Tech news", "📰 *This week in tech*\n\n[What happened]\n\n*Why it matters to you:* [one or two lines]\n\nSource: [link]"),
    1: ("Practical tip", "💡 *Tip of the week: [topic]*\n\n1. [step]\n2. [step]\n3. [step]\n\nForward this to someone who needs it."),
    3: ("Important update", "📢 *Important: [scheme / deadline / change]*\n\nWho it affects: [who]\nWhat to do: [action]\nLast date: [date]\n\nOfficial source: [link]"),
    4: ("Offer", "🎁 *[Offer name]*\n\n[What you get]\nValid till: [date]\n\n👉 [link]"),
    5: ("Story or poll", "🤝 *From Maveric Infotech*\n\n[A client story, one of your services, or a question for a poll]"),
}
CATEGORIES = [name for name, _ in WEEKLY_PLAN.values()]

DEFAULT_SETTINGS = {
    "channel_name": "Maveric Pulse",
    "channel_link": "",
    "community_name": "",
    "invite": ("Hi {name}, I've started *Maveric Pulse*, a WhatsApp channel with tech updates, useful tips "
               "and offers from Maveric Infotech. Follow it here: {link}\n"
               "Your number stays hidden from other followers.\n\n"
               "Reply STOP if you don't want these messages."),
    "disclosure": "ℹ️ Referral link: I may earn a commission if you buy through it.",
    "time": "10:00",
    "provider": "Claude",
    "claude_model": "claude-opus-5-5",
    "gemini_model": "gemini-4-hydrogen",
    "language": "English",
}


def new_post(date, time, category=CATEGORIES[0], text="", referral=False, image=""):
    return {"id": uuid.uuid4().hex, "date": date, "time": time, "category": category,
            "text": text, "referral": referral, "image": image, "status": DRAFT,
            "to": CHANNEL, "repeat": ONCE}


def when(post):
    """Date and time of a post; raises ValueError if either is badly typed."""
    return dt.datetime.strptime(f"{post['date']} {post['time']}", "%Y-%m-%d %H:%M")


def next_date(post, today):
    """The next day a repeating post is due, always after today. Missed days are not piled up."""
    day = dt.date.fromisoformat(post["date"])
    anchor = post.get("anchor") or day.day      # "the 31st" stays the 31st after a short month
    while True:
        if post["repeat"] == MONTHLY:
            year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
            day = dt.date(year, month, min(anchor, calendar.monthrange(year, month)[1]))
        else:
            day += dt.timedelta(days=1 if post["repeat"] == DAILY else 7)
        if day > today:
            return day


def blanks(text):
    """Template placeholders that have not been filled in yet."""
    return re.findall(r"\[[^\[\]\n]+\]", text)


def final_text(post, settings):
    text = post["text"].strip()
    note = settings.get("disclosure", "").strip()
    if post.get("referral") and note and note not in text:
        text = f"{text}\n\n{note}"
    return text


def invite_message(settings, name="[Name]"):
    link = settings.get("channel_link", "").strip() or "[channel link]"
    return settings["invite"].replace("{name}", name).replace("{link}", link)


def fill_week(posts, today, time):
    """Add starter drafts for the next 7 days, skipping dates that already have a post."""
    taken = {p["date"] for p in posts}
    added = []
    for offset in range(1, 8):
        day = today + dt.timedelta(days=offset)
        date = day.isoformat()
        if day.weekday() in WEEKLY_PLAN and date not in taken:
            category, text = WEEKLY_PLAN[day.weekday()]
            added.append(new_post(date, time, category, text, referral=category == "Offer"))
    posts.extend(added)
    return added


def due(posts, now):
    """Ready posts whose time has arrived, oldest first."""
    return sorted((p for p in posts if p["status"] == READY and when(p) <= now), key=when)


class Store:
    def __init__(self, folder):
        self.folder = folder
        self.path = os.path.join(folder, "posts.json")
        self.posts, self.settings = [], dict(DEFAULT_SETTINGS)
        if os.path.exists(self.path):
            # a damaged file raises here, so it is never silently overwritten with an empty one
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self.posts = data.get("posts", [])
            self.settings.update(data.get("settings", {}))

    def save(self):
        os.makedirs(self.folder, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"posts": self.posts, "settings": self.settings}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
