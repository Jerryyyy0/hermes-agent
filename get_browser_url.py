#!/usr/bin/env python3
"""Get browser tab URLs on macOS via AppleScript.

Usage:
    python3 get_browser_url.py
    python3 get_browser_url.py --browser "Google Chrome"
    python3 get_browser_url.py --all --browser "Google Chrome"
    python3 get_browser_url.py --json
    python3 get_browser_url.py --list
"""

import argparse
import json
import subprocess
import sys
from typing import NamedTuple


class BrowserScripts(NamedTuple):
    url: str
    title: str | None
    all_tabs: str | None = None


def chromium_scripts(app: str) -> BrowserScripts:
    return BrowserScripts(
        url=f'tell application "{app}" to return URL of active tab of front window',
        title=f'tell application "{app}" to return title of active tab of front window',
        all_tabs=(
            f'tell application "{app}"\n'
            '  set output to ""\n'
            '  repeat with w in windows\n'
            '    set winIdx to id of w\n'
            '    repeat with t in tabs of w\n'
            '      set output to output & winIdx & "|" & (index of t) & "|" & (URL of t) & "|" & (title of t) & linefeed\n'
            '    end repeat\n'
            '  end repeat\n'
            '  return output\n'
            'end tell'
        ),
    )


BROWSERS: dict[str, BrowserScripts] = {
    "Safari": BrowserScripts(
        url='tell application "Safari" to return URL of front document',
        title='tell application "Safari" to return name of front document',
    ),
    "Google Chrome": chromium_scripts("Google Chrome"),
    "Arc": chromium_scripts("Arc"),
    "Brave Browser": chromium_scripts("Brave Browser"),
    "Microsoft Edge": chromium_scripts("Microsoft Edge"),
    "Vivaldi": chromium_scripts("Vivaldi"),
    "Opera": chromium_scripts("Opera"),
    "Chromium": chromium_scripts("Chromium"),
    "Orion": BrowserScripts(
        url='tell application "Orion" to return URL of front document',
        title='tell application "Orion" to return name of front document',
    ),
    "SigmaOS": chromium_scripts("SigmaOS"),
    "Firefox": BrowserScripts(
        url=(
            'tell application "System Events" to set frontmost of process "firefox" to true\n'
            'delay 0.1\n'
            'tell application "System Events"\n'
            '  keystroke "l" using command down\n'
            '  keystroke "c" using command down\n'
            '  key code 53\n'
            'end tell\n'
            'delay 0.05\n'
            'return the clipboard'
        ),
        title=None,
    ),
}


def osascript(script: str, *, timeout: int = 5) -> str:
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.rstrip("\n")


def get_frontmost_app() -> str | None:
    script = (
        'tell application "System Events"\n'
        '  return name of first application process whose frontmost is true\n'
        'end tell'
    )
    try:
        return osascript(script)
    except (RuntimeError, subprocess.TimeoutExpired):
        return None


def find_browser(name: str) -> tuple[str, BrowserScripts] | None:
    normalized = name.casefold()
    for browser, scripts in BROWSERS.items():
        if browser.casefold() in normalized or normalized in browser.casefold():
            return browser, scripts
    return None


def get_browser_info(browser_name: str | None = None) -> dict[str, str | None] | None:
    selected = find_browser(browser_name or get_frontmost_app() or "")
    if selected is None:
        return None

    browser, scripts = selected
    try:
        url = osascript(scripts.url)
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Failed to get URL from {browser}: {exc}") from exc

    title = None
    if scripts.title:
        try:
            title = osascript(scripts.title)
        except (RuntimeError, subprocess.TimeoutExpired):
            pass

    return {"url": url, "title": title, "browser": browser} if url else None


def get_all_tabs(browser_name: str) -> list[dict[str, str | int]]:
    selected = find_browser(browser_name)
    if selected is None:
        raise RuntimeError(f"Unsupported browser: {browser_name}")

    browser, scripts = selected
    if scripts.all_tabs is None:
        raise RuntimeError(f"Listing all tabs is not supported for {browser}")

    output = osascript(scripts.all_tabs, timeout=10)
    tabs: list[dict[str, str | int]] = []
    for line in output.splitlines():
        parts = line.split("|", 3)
        if len(parts) != 4:
            continue
        window_id, tab_index, url, title = parts
        tabs.append(
            {
                "window_id": window_id,
                "tab_index": int(tab_index),
                "url": url,
                "title": title,
            }
        )
    return tabs


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Get browser tab URLs on macOS.")
    parser.add_argument("--browser", "-b", help="Browser name; defaults to the frontmost app.")
    parser.add_argument("--all", "-a", action="store_true", help="List every tab in the selected browser.")
    parser.add_argument("--json", "-j", action="store_true", help="Output JSON.")
    parser.add_argument("--list", action="store_true", help="Output URL and title on separate lines.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        if args.all:
            tabs = get_all_tabs(args.browser or "Google Chrome")
            if args.json:
                print(json.dumps(tabs, ensure_ascii=False, indent=2))
            else:
                for tab in tabs:
                    print(f"[Window {tab['window_id']} - Tab {tab['tab_index']}] {tab['title']}")
                    print(f"  {tab['url']}\n")
            return 0

        info = get_browser_info(args.browser)
        if info is None:
            print("Error: No supported browser is selected or frontmost.", file=sys.stderr)
            return 1

        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        elif args.list:
            print(info["url"])
            print(info.get("title") or "(no title)")
        else:
            print(info["url"])
        return 0
    except (RuntimeError, subprocess.TimeoutExpired, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())