#!/usr/bin/env python3
"""
get_browser_url.py — Get the active tab URL from the frontmost browser on macOS.

Uses AppleScript to query Safari, Google Chrome, Arc, Brave, Edge, Vivaldi, Opera,
Firefox, Orion, and SigmaOS. Detects which one is frontmost and returns its URL.

Requires Accessibility permissions for the calling app (Terminal/iTerm/VS Code/etc.)
on first run. macOS will prompt you.

Usage:
    python3 get_browser_url.py            # returns just the URL
    python3 get_browser_url.py --json     # returns {"url": "...", "title": "..."}
    python3 get_browser_url.py --list       # returns URL and title on separate lines
"""

import subprocess
import sys
import json
import argparse


# ── AppleScript per browser ──────────────────────────────────────────────────
# These are ordered by probability of being frontmost for performance.

SCRIPTS: dict[str, tuple[str, str]] = {
    "Safari": (
        'tell application "Safari" to return URL of front document',
        'tell application "Safari" to return name of front document',
    ),
    "Google Chrome": (
        'tell application "Google Chrome" to return URL of active tab of front window',
        'tell application "Google Chrome" to return title of active tab of front window',
    ),
    "Arc": (
        'tell application "Arc" to return URL of active tab of front window',
        'tell application "Arc" to return title of active tab of front window',
    ),
    "Brave Browser": (
        'tell application "Brave Browser" to return URL of active tab of front window',
        'tell application "Brave Browser" to return title of active tab of front window',
    ),
    "Microsoft Edge": (
        'tell application "Microsoft Edge" to return URL of active tab of front window',
        'tell application "Microsoft Edge" to return title of active tab of front window',
    ),
    "Vivaldi": (
        'tell application "Vivaldi" to return URL of active tab of front window',
        'tell application "Vivaldi" to return title of active tab of front window',
    ),
    "Opera": (
        'tell application "Opera" to return URL of active tab of front window',
        'tell application "Opera" to return title of active tab of front window',
    ),
    "Firefox": (
        'tell application "System Events" to set frontmost of process "firefox" to true\n'
        'delay 0.1\n'
        'tell application "System Events"\n'
        '    keystroke "l" using command down\n'
        '    keystroke "c" using command down\n'
        '    keystroke tab using command down\n'
        'end tell\n'
        'delay 0.05\n'
        'return (the clipboard)',
        None,  # Firefox title is unreliable via this method
    ),
    "Orion": (
        'tell application "Orion" to return URL of front document',
        'tell application "Orion" to return name of front document',
    ),
    "SigmaOS": (
        'tell application "SigmaOS" to return URL of active tab of front window',
        'tell application "SigmaOS" to return title of active tab of front window',
    ),
    "Chromium": (
        'tell application "Chromium" to return URL of active tab of front window',
        'tell application "Chromium" to return title of active tab of front window',
    ),
}


def osascript(script: str) -> str:
    """Run an AppleScript and return stdout (strip trailing newline)."""
    result = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip())
    return result.stdout.rstrip("\n")


def get_frontmost_app() -> str | None:
    """Return the name of the frontmost (active) application."""
    script = (
        'tell application "System Events"\n'
        '    set frontApp to name of first application process whose frontmost is true\n'
        '    return frontApp\n'
        'end tell'
    )
    try:
        return osascript(script)
    except RuntimeError:
        return None


def get_browser_info() -> dict | None:
    """Detect the frontmost browser and return {'url': ..., 'title': ...} or None."""
    front_app = get_frontmost_app()
    if not front_app:
        return None

    browser = None
    # Find a matching script key (handle "Google Chrome" vs "Chrome" etc.)
    for name in SCRIPTS:
        if name.lower() in front_app.lower():
            browser = name
            break

    if not browser:
        return None

    url_script, title_script = SCRIPTS[browser]
    url = title = None

    # Get URL
    try:
        url = osascript(url_script)
    except (RuntimeError, subprocess.TimeoutExpired) as e:
        # Firefox method may have already set clipboard
        if browser == "Firefox":
            import subprocess as sp_clip
            clip = sp_clip.run(["pbpaste"], capture_output=True, text=True, timeout=2)
            url = clip.stdout.rstrip("\n") if clip.returncode == 0 else None
        else:
            raise RuntimeError(f"Failed to get URL from {browser}: {e}") from e

    # Get title
    if title_script:
        try:
            title = osascript(title_script)
        except (RuntimeError, subprocess.TimeoutExpired):
            title = None
    else:
        title = None

    if not url:
        return None

    return {"url": url, "title": title, "browser": browser}


def main():
    parser = argparse.ArgumentParser(
        description="Get the active tab URL from the frontmost browser on macOS."
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output as JSON object with url, title, and browser fields.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Output URL and title on separate lines (URL first, then title).",
    )
    args = parser.parse_args()

    info = get_browser_info()
    if not info:
        print("Error: No supported browser is frontmost or running.", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(info, ensure_ascii=False, indent=2))
    elif args.list:
        print(info["url"])
        print(info.get("title") or "(no title)")
    else:
        print(info["url"])


if __name__ == "__main__":
    main()
