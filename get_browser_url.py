#!/usr/bin/env python3
"""
获取当前浏览器（Chrome / Safari / Arc / Edge）活动标签页的 URL。
macOS 上通过 AppleScript / JXA 实现。
"""

import subprocess
import sys
import json

BROWSER_APPS = {
    "Google Chrome": (
        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
        'if frontApp is "Google Chrome" then\n'
        '  tell application "Google Chrome"\n'
        '    set currentURL to URL of active tab of front window\n'
        '    return currentURL\n'
        '  end tell\n'
        'end if'
    ),
    "Safari": (
        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
        'if frontApp is "Safari" then\n'
        '  tell application "Safari"\n'
        '    set currentURL to URL of current tab of front window\n'
        '    return currentURL\n'
        '  end tell\n'
        'end if'
    ),
    "Arc": (
        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
        'if frontApp is "Arc" then\n'
        '  tell application "Arc"\n'
        '    set currentURL to URL of active tab of front window\n'
        '    return currentURL\n'
        '  end tell\n'
        'end if'
    ),
    "Microsoft Edge": (
        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
        'if frontApp is "Microsoft Edge" then\n'
        '  tell application "Microsoft Edge"\n'
        '    set currentURL to URL of active tab of front window\n'
        '    return currentURL\n'
        '  end tell\n'
        'end if'
    ),
    "Brave Browser": (
        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
        'if frontApp is "Brave Browser" then\n'
        '  tell application "Brave Browser"\n'
        '    set currentURL to URL of active tab of front window\n'
        '    return currentURL\n'
        '  end tell\n'
        'end if'
    ),
}


def get_url_from_frontmost_browser() -> str | None:
    """尝试从最前端的浏览器获取当前 URL。"""
    # 先找前端应用
    front_app_cmd = (
        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
        'return frontApp'
    )
    try:
        front_app = subprocess.run(
            ["osascript", "-e", front_app_cmd],
            capture_output=True, text=True, timeout=5
        ).stdout.strip()
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        front_app = None

    if not front_app:
        return None

    script = BROWSER_APPS.get(front_app)
    if not script:
        print(f"当前前端应用是 {front_app}，不支持或不是浏览器。", file=sys.stderr)
        return None

    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True, text=True, timeout=5
        )
        if result.returncode == 0:
            return result.stdout.strip()
        else:
            print(f"AppleScript 错误: {result.stderr.strip()}", file=sys.stderr)
            return None
    except subprocess.TimeoutExpired:
        print("获取 URL 超时", file=sys.stderr)
        return None


def get_all_tabs_urls(browser: str = "Google Chrome") -> list[dict]:
    """获取指定浏览器所有窗口所有标签页的 URL。"""
    if browser not in BROWSER_APPS:
        print(f"不支持的浏览器: {browser}", file=sys.stderr)
        return []

    script = (
        f'tell application "{browser}"\n'
        '  set allTabs to {}\n'
        '  repeat with w in windows\n'
        '    repeat with t in tabs of w\n'
        '      set end of allTabs to {{url:URL of t, title:title of t}} as record\n'
        '    end repeat\n'
        '  end repeat\n'
        '  return allTabs\n'
        'end tell'
    )

    # JSON 化输出 — Python 端不好解析 AppleScript record，走文本
    script_text = (
        f'tell application "{browser}"\n'
        '  set output to ""\n'
        '  repeat with w in windows\n'
        '    set winIdx to id of w\n'
        '    repeat with t in tabs of w\n'
        '      set output to output & winIdx & "|" & (index of t) & "|" & (URL of t) & "|" & (title of t) & linefeed\n'
        '    end repeat\n'
        '  end repeat\n'
        '  return output\n'
        'end tell'
    )

    try:
        result = subprocess.run(
            ["osascript", "-e", script_text],
            capture_output=True, text=True, timeout=10
        )
        if result.returncode != 0:
            print(f"错误: {result.stderr.strip()}", file=sys.stderr)
            return []

        tabs = []
        for line in result.stdout.strip().splitlines():
            parts = line.split("|", 3)
            if len(parts) == 4:
                tabs.append({
                    "window_id": parts[0],
                    "tab_index": int(parts[1]),
                    "url": parts[2],
                    "title": parts[3],
                })
        return tabs
    except subprocess.TimeoutExpired:
        print("获取所有标签页超时", file=sys.stderr)
        return []


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="获取浏览器 URL 工具 (macOS)")
    parser.add_argument("--all", "-a", action="store_true",
                        help="获取指定浏览器所有标签页 URL（默认仅当前激活标签页）")
    parser.add_argument("--browser", "-b", default=None,
                        help="指定浏览器名称，如 'Google Chrome'（默认自动检测前端浏览器）")
    parser.add_argument("--json", "-j", action="store_true",
                        help="以 JSON 格式输出")
    args = parser.parse_args()

    if args.all:
        browser = args.browser or "Google Chrome"
        tabs = get_all_tabs_urls(browser)
        if args.json:
            print(json.dumps(tabs, ensure_ascii=False, indent=2))
        else:
            for t in tabs:
                print(f"[窗口 {t['window_id']} - 标签 {t['tab_index']}] {t['title']}")
                print(f"  {t['url']}\n")
    else:
        browser = args.browser
        if browser:
            script = BROWSER_APPS.get(browser)
            if script is None:
                print(f"不支持的浏览器: {browser}", file=sys.stderr)
                sys.exit(1)
            try:
                result = subprocess.run(
                    ["osascript", "-e", script.replace(
                        'tell application "System Events" to set frontApp to name of first process whose frontmost is true\n'
                        'if frontApp is "BROWSER" then\n',
                        "").replace(
                        'end if',
                        ""
                    )] if False else ["osascript", "-e",
                        f'tell application "{browser}"\n'
                        f'  set currentURL to URL of active tab of front window\n'
                        f'  return currentURL\n'
                        f'end tell'
                    ],
                    capture_output=True, text=True, timeout=5
                )
                url = result.stdout.strip() if result.returncode == 0 else None
            except:
                url = None
        else:
            url = get_url_from_frontmost_browser()

        if url:
            if args.json:
                print(json.dumps({"url": url}, ensure_ascii=False, indent=2))
            else:
                print(url)
        else:
            print("无法获取当前浏览器 URL", file=sys.stderr)
            sys.exit(1)
