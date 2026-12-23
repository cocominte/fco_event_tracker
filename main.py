"""Desktop app that lists ongoing FC Online (Vietnam) events.

Install once:  pip install requests beautifulsoup4
Run:           python main.py
"""
import json
import os
import queue
import re
import sys
import threading
import time
import tkinter as tk
import unicodedata
import webbrowser
from datetime import date, datetime, timedelta, timezone
from tkinter import messagebox, ttk

import requests
from bs4 import BeautifulSoup

URL = "https://fconline.garena.vn/tin-tuc/su-kien/"
PAGE_COUNT = 3  # news pages to scan; raise it if long-running events are missed
HEADERS = {  # look like a browser, some sites stall unknown clients
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "vi-VN,vi;q=0.9",
}
SESSION = requests.Session()  # reuse connections
DELETED_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "deleted.json")
ADDED_FILE = os.path.join(os.path.dirname(DELETED_FILE), "added.json")
VN_TIME = timezone(timedelta(hours=7))

# The website is in Vietnamese, so the patterns below must stay in Vietnamese.
DATE = r"(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?"
TIME = r"(?:\s*\(?\d{1,2}\s*(?:[h:g]\s*\d{0,2})\)?(?:\s*ngày)?)?"
DATE_RANGE = re.compile(
    rf"{DATE}{TIME}\s*(?:–|—|-|~|đến hết|đến)(?:{TIME})?\s*(?:ngày\s*)?{DATE}", re.I)
DATE_LABEL = r"thời gian|diễn ra từ"  # "duration", "runs from"
TOP_UP_TITLE = "gói nạp"              # top-up package posts are skipped
RELATED_HEADING = "CÁC TIN LIÊN QUAN"  # "related news"
NOT_EVENT_SITES = r"//(?:www\.)?(?:fconline|hocvien|dc|hotro|ranking|resetpass|coupon|khoatk)[.]"


def today_in_vietnam():
    return datetime.now(VN_TIME).date()


def fetch(url, **params):
    for attempt in range(1, 4):
        try:
            response = SESSION.get(url, params=params, headers=HEADERS, timeout=(10, 30))
            response.raise_for_status()
            break
        except requests.RequestException as e:
            print(f"  attempt {attempt} failed: {type(e).__name__}", flush=True)
            if attempt == 3:
                raise
            time.sleep(2)
    response.encoding = "utf-8"
    time.sleep(0.5)  # be gentle with the server
    return BeautifulSoup(response.text, "html.parser")


def fetch_article_list():
    """Return {url: (title, published_date)}."""
    articles = {}
    for page in range(1, PAGE_COUNT + 1):
        for a in fetch(URL, paged=page).select("a[href]"):
            text = a.get_text(" ", strip=True)
            match = re.match(r"(\d{2}/\d{2}/\d{4})\s+(.+)", text)
            if match:
                published = datetime.strptime(match[1], "%d/%m/%Y").date()
                articles[a["href"]] = (a.get("title") or match[2][:100], published)
    return articles


def find_period(content, published):
    """Return (start, end) of the event, or None if no date range is found."""
    text = " ".join(content.split())
    periods = []
    for label in re.finditer(DATE_LABEL, text, re.I):
        match = DATE_RANGE.search(text[label.end(): label.end() + 90])
        if not match:
            continue
        d1, m1, y1, d2, m2, y2 = match.groups()
        try:
            end_year = int(y2 or y1 or published.year)
            start = date(int(y1 or end_year), int(m1), int(d1))
            end = date(end_year, int(m2), int(d2))
            if end < start:  # spans New Year
                if y2:
                    start = start.replace(year=start.year - 1)
                else:
                    end = end.replace(year=end.year + 1)
        except ValueError:
            continue
        periods.append((start, end))
    if not periods:
        return None
    return min(p[0] for p in periods), max(p[1] for p in periods)


def link_key(link):
    """Ignore scheme, letter case and trailing slash when comparing links."""
    return re.sub(r"^https?://", "", link.strip().lower()).rstrip("/")


def scan(report):
    """Scrape the site and return (ongoing, unknown). report(str) gets progress."""
    ongoing, unknown = [], []
    today = today_in_vietnam()
    report("Loading article list...")
    articles = {
        url: info for url, info in fetch_article_list().items()
        if "goi-nap" not in url
        and TOP_UP_TITLE not in unicodedata.normalize("NFC", info[0]).lower()
    }
    for i, (url, (title, published)) in enumerate(articles.items(), 1):
        report(f"Reading article {i}/{len(articles)}...")
        try:
            page = fetch(url)
        except requests.RequestException as e:
            print("Failed to load", url, e)
            unknown.append((title, url))
            continue
        content = page.get_text(" ").split(RELATED_HEADING)[0]
        period = find_period(content, published)
        # prefer the event site where rewards are claimed, else the article
        link = next((a["href"] for a in page.select("a[href*='.fconline.garena.vn']")
                     if not re.search(NOT_EVENT_SITES, a["href"])), url)
        if period is None:
            unknown.append((title, link))
        elif period[0] <= today <= period[1]:
            ongoing.append((period[1], title, link))

    # one row per link, keeping the latest end date
    unique = {}
    for event in sorted(ongoing, reverse=True):
        unique.setdefault(link_key(event[2]), event)
    seen = set(unique)
    remaining = []
    for title, link in unknown:
        if link_key(link) not in seen:
            seen.add(link_key(link))
            remaining.append((title, link))
    return sorted(unique.values()), remaining


def load_deleted():
    """Return {link_key: [title, link]}."""
    try:
        with open(DELETED_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def save_deleted(data):
    with open(DELETED_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_added():
    """Return [{title, link, end}], end is "YYYY-MM-DD" or null."""
    try:
        with open(ADDED_FILE, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def save_added(data):
    with open(ADDED_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


class App:
    def __init__(self, root):
        self.root = root
        root.title("FC Online Events")
        root.geometry("860x560")
        try:
            self.deleted = load_deleted()
            self.added = load_added()
        except (OSError, ValueError) as e:
            messagebox.showerror("Error", f"Cannot read saved data:\n{e}")
            raise SystemExit(1)
        self.events = ([], [])
        self.messages = queue.Queue()

        toolbar = ttk.Frame(root, padding=8)
        toolbar.pack(fill="x")
        self.rescan_button = ttk.Button(toolbar, text="Rescan", command=self.start_scan)
        self.rescan_button.pack(side="left")
        ttk.Button(toolbar, text="Deleted list", command=self.show_deleted).pack(side="left", padx=6)
        ttk.Button(toolbar, text="Add event", command=self.show_add).pack(side="left")
        self.status = ttk.Label(toolbar)
        self.status.pack(side="left", padx=6)

        # scrollable area
        self.canvas = tk.Canvas(root, highlightthickness=0)
        scrollbar = ttk.Scrollbar(root, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.frame = ttk.Frame(self.canvas, padding=8)
        window = self.canvas.create_window(0, 0, window=self.frame, anchor="nw")
        self.frame.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(window, width=e.width))
        root.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units"))

        self.start_scan()

    def start_scan(self):
        self.rescan_button.state(["disabled"])
        threading.Thread(target=self.scan_in_background, daemon=True).start()
        self.poll()

    def scan_in_background(self):  # separate thread keeps the window responsive
        try:
            result = scan(lambda text: self.messages.put(("progress", text)))
            self.messages.put(("done", result))
        except Exception as e:
            self.messages.put(("error", f"{type(e).__name__}: {e}"))

    def poll(self):
        while not self.messages.empty():
            kind, value = self.messages.get()
            if kind == "progress":
                self.status.config(text=value)
                continue
            self.rescan_button.state(["!disabled"])
            if kind == "done":
                self.events = value
                self.status.config(text=f"Updated {today_in_vietnam():%d/%m/%Y}")
                self.render()
            else:
                self.status.config(text="Scan failed")
                messagebox.showerror("Scan failed", value)
            return
        self.root.after(100, self.poll)

    def render(self):
        for child in self.frame.winfo_children():
            child.destroy()
        ongoing = list(self.events[0])
        unknown = [(None, title, link) for title, link in self.events[1]]
        found = {link_key(e[2]) for e in ongoing + unknown}
        for item in self.added:  # manual events, skip ones the scan already has
            if link_key(item["link"]) in found:
                continue
            end = date.fromisoformat(item["end"]) if item["end"] else None
            if end is None:
                unknown.append((None, item["title"], item["link"]))
            elif end >= today_in_vietnam():
                ongoing.append((end, item["title"], item["link"]))
        self.section("ONGOING", sorted(ongoing))
        self.section("UNKNOWN DATES", unknown)

    def section(self, heading, events):
        ttk.Label(self.frame, text=heading, font=("Segoe UI", 12, "bold")).pack(anchor="w", pady=(6, 4))
        for end, title, link in events:
            if link_key(link) in self.deleted:
                continue
            row = ttk.Frame(self.frame)
            row.pack(fill="x", pady=3)
            ttk.Button(row, text="X", width=3,
                       command=lambda t=title, l=link: self.delete(t, l)).pack(side="right", anchor="n")
            if end:
                self.deadline_badge(row, end).pack(side="right", anchor="n", padx=10)
            ttk.Label(row, text=title, wraplength=600, justify="left").pack(anchor="w")
            url = tk.Label(row, text=link, fg="#1a5fd0", cursor="hand2")
            url.pack(anchor="w")
            url.bind("<Button-1>", lambda e, l=link: webbrowser.open(l))

    def deadline_badge(self, parent, end):
        """Colored badge: red = urgent, orange = this week, green = later."""
        days = (end - today_in_vietnam()).days
        color = "#d32f2f" if days <= 1 else "#ef6c00" if days <= 7 else "#2e7d32"
        headline = "ENDS TODAY" if days == 0 else f"{days} day{'s' if days != 1 else ''} left"
        return tk.Label(parent, text=f"{headline}\nends {end:%d/%m}", bg=color, fg="white",
                        font=("Segoe UI", 9, "bold"), width=14, pady=2)

    def delete(self, title, link):
        self.deleted[link_key(link)] = [title, link]
        save_deleted(self.deleted)
        self.render()

    def add_event(self, title, link, end_text):
        """Save a manual event. Return an error message, or None if added."""
        title, link, end_text = title.strip(), link.strip(), end_text.strip()
        if not title or not link.startswith(("http://", "https://")):
            return "Enter a title and a link starting with http:// or https://"
        end = None
        if end_text:
            try:
                end = datetime.strptime(end_text, "%d/%m/%Y").date()
            except ValueError:
                return "End date must look like 31/12/2026"
            if end < today_in_vietnam():
                return "That event has already ended"
        key = link_key(link)
        shown = [e[2] for e in self.events[0]] + [e[1] for e in self.events[1]]
        shown += [item["link"] for item in self.added]
        if key in self.deleted:  # adding a deleted link brings it back
            del self.deleted[key]
            save_deleted(self.deleted)
        elif key in map(link_key, shown):
            return "This link is already in the list"
        if key not in [link_key(item["link"]) for item in self.added]:
            self.added.append({"title": title, "link": link,
                               "end": end.isoformat() if end else None})
            save_added(self.added)
        self.render()
        return None

    def show_add(self):
        window = tk.Toplevel(self.root)
        window.title("Add event")
        entries = []
        for row, label in enumerate(("Title", "Link", "End date (dd/mm/yyyy, optional)")):
            ttk.Label(window, text=label).grid(row=row, column=0, sticky="w", padx=8, pady=4)
            entry = ttk.Entry(window, width=50)
            entry.grid(row=row, column=1, padx=8, pady=4)
            entries.append(entry)

        def submit():
            error = self.add_event(*(entry.get() for entry in entries))
            if error:
                messagebox.showwarning("Cannot add", error, parent=window)
            else:
                window.destroy()

        ttk.Button(window, text="Add", command=submit).grid(row=3, column=1, sticky="e", padx=8, pady=8)

    def show_deleted(self):
        window = tk.Toplevel(self.root)
        window.title("Deleted list")
        window.geometry("700x360")
        listbox = tk.Listbox(window)
        listbox.pack(fill="both", expand=True, padx=8, pady=8)
        keys = list(self.deleted)
        for key in keys:
            title, link = self.deleted[key]
            listbox.insert("end", f"{title}  |  {link}")

        def restore():
            for i in reversed(listbox.curselection()):
                self.deleted.pop(keys.pop(i), None)
                listbox.delete(i)
            save_deleted(self.deleted)
            self.render()

        ttk.Button(window, text="Restore selected", command=restore).pack(pady=(0, 8))


if __name__ == "__main__":
    if sys.stdout:  # allow printing Vietnamese titles/links on Windows terminals
        sys.stdout.reconfigure(encoding="utf-8")
    root = tk.Tk()
    App(root)
    root.mainloop()
