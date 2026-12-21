"""Pick an emoji for a todo based on keywords in its text.

Rules are checked top to bottom and the first match wins, so put specific
topics (dentist, car) above general verbs (call, fix, buy). Keywords match
whole words, plus simple endings: "call" matches "calls", "calling", "called"
(but "car" does not match "card").
Phrases with spaces ("oil change") work too. Add your own rules anywhere.
"""

import re

DEFAULT_EMOJI = "🧾"

RULES: list[tuple[str, list[str]]] = [
    # Health
    ("🦷", ["dentist", "dental", "teeth", "tooth", "floss"]),
    ("💊", ["pharmacy", "prescription", "meds", "medicine", "medication", "pill", "refill"]),
    ("🩺", ["doctor", "dr", "checkup", "check-up", "physical", "clinic", "hospital"]),
    ("🏋️", ["gym", "workout", "exercise", "run", "jog", "lift", "yoga", "stretch"]),
    ("💇", ["haircut", "barber", "salon"]),
    # Plans and reading (above errands, so "return library books" is 📚)
    ("📅", ["appointment", "meeting", "schedule", "reschedule", "book a", "calendar", "rsvp"]),
    ("📚", ["read", "book", "books", "library", "study", "homework", "class", "course", "learn"]),
    # Home and errands
    ("🚗", ["car", "oil change", "registration", "tire", "tyre", "mechanic", "gas", "inspection", "dmv", "license"]),
    ("🌱", ["plant", "garden", "mow", "lawn", "weed", "seeds"]),
    ("🐾", ["dog", "cat", "pet", "vet", "litter", "walk the dog"]),
    ("🧺", ["laundry", "wash clothes", "fold"]),
    ("🧹", ["clean", "vacuum", "mop", "dust", "tidy", "dishes", "declutter"]),
    ("🗑️", ["trash", "garbage", "recycling", "bins"]),
    ("🍳", ["cook", "dinner", "lunch", "breakfast", "recipe", "meal", "bake"]),
    ("🛒", ["buy", "groceries", "grocery", "shop", "shopping", "order", "milk", "eggs", "bread", "store", "amazon"]),
    ("📦", ["package", "parcel", "ship", "return", "mail", "post office", "ups", "fedex", "usps"]),
    # Money
    ("💸", ["pay", "bill", "invoice", "rent", "mortgage", "bank", "tax", "taxes", "budget", "venmo", "transfer", "refund"]),
    ("🚫", ["cancel", "unsubscribe"]),
    # Tech
    ("💾", ["backup", "back up", "nas", "sync"]),
    ("💻", [
        "code", "bug", "deploy", "script", "python", "javascript", "js", "autohotkey", "ahk",
        "hotstring", "hotkey", "computer", "laptop", "server", "docker", "git", "github",
        "password", "wifi", "router", "app", "website",
    ]),
    ("📸", ["photo", "photos", "picture", "pictures", "camera"]),
    # People and plans
    ("🎁", ["gift", "present", "birthday", "anniversary", "christmas", "wrap"]),
    ("✈️", ["flight", "trip", "travel", "vacation", "hotel", "pack", "passport", "cabin", "airport"]),
    ("📞", ["call", "phone", "ring", "voicemail", "text"]),
    ("📧", ["email", "e-mail", "reply", "inbox", "respond", "message", "send"]),
    ("📝", ["write", "draft", "note", "notes", "form", "sign", "fill out", "paperwork"]),
    ("🔧", ["fix", "repair", "replace", "install", "assemble", "build"]),
]

URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)


def _compile(keywords: list[str]) -> re.Pattern:
    words = "|".join(re.escape(k).replace(r"\ ", r"\s+") for k in keywords)
    return re.compile(rf"\b(?:{words})(?:s|es|ing|ed)?\b", re.IGNORECASE)


_COMPILED = [(emoji, _compile(keywords)) for emoji, keywords in RULES]


def todo_emoji(task: str | None) -> str:
    # Ignore URLs so "Read https://docs.python.org/..." matches "read", not "python"
    text = URL_RE.sub(" ", task or "")
    for emoji, pattern in _COMPILED:
        if pattern.search(text):
            return emoji
    return DEFAULT_EMOJI
