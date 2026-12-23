# FCO Event Tracker

A small desktop app that tracks ongoing FC Online (Vietnam) free events, so you don't miss your daily rewards.

<!-- Take a screenshot of the app and save it as docs/screenshot.png -->
![App screenshot](assets/screenshot.png)

## Features

- Fetches events from the [FC Online news page](https://fconline.garena.vn/tin-tuc/su-kien/)
- Shows the time left for each event, color-coded by urgency (red, orange, green)
- Opens an event page when you click its link
- Hides events you don't care about with the **X** button, with the option to restore them
- Skips top-up package posts and duplicate links

## Requirements

- Python 3.9 or later (with Tkinter)
- Internet connection

## Installation

```bash
git clone https://github.com/cocominte/fco_event_tracker.git
cd fco_event_tracker
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python main.py
```

The app interface is in English; event titles stay in Vietnamese.

| Action | Result |
|---|---|
| Click a link | Opens the event page in your browser |
| **X** | Hides the event and saves it to `deleted.json` |
| **Danh sách đã xóa** (Deleted list) | View and restore hidden events |
| **Quét lại** (Rescan) | Fetches the latest data |

## Configuration

In `main.py`, change `SO_TRANG` to set how many news pages are scanned (default: 3).

## Limitations

- Dates are parsed from article text, so they may be wrong or missing. Events with unreadable dates appear under **Chưa rõ thời gian** (Unknown dates).
- The app may stop working if the website layout changes.
- It does not log in or claim rewards for you.

## Disclaimer

This is a personal project and is **not affiliated with Garena or EA**.