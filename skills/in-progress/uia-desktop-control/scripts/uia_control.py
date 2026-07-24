"""Background Windows desktop control via UIAutomation (pywinauto).

Actions use UIAutomation control patterns (Invoke / SelectionItem / Toggle /
Value) so they do NOT move the physical mouse or steal keyboard focus. Only the
`click-input` action falls back to real input for controls that expose no
pattern (e.g. custom-drawn canvases).

Window lookup uses Win32 EnumWindows first to grab an HWND, then connects UIA
scoped to that single window. Never enumerate the whole desktop with
Desktop(backend="uia").windows() on a busy machine -- it is very slow.

Usage:
  python uia_control.py open   --path "explorer.exe" --args "D:\\"
  python uia_control.py open   --path "C:\\...\\PixelComposer.exe"
  python uia_control.py find   --title-contains "(D:)" [--class CabinetWClass]
  python uia_control.py tree   --hwnd 264916 [--depth 4] [--grep 搜尋]
  python uia_control.py get    --hwnd 264916 --auto-id TextBox --name-contains 搜尋
  python uia_control.py set    --hwnd 264916 --auto-id TextBox --name-contains 搜尋 --text "HELLO"
  python uia_control.py invoke --hwnd 264916 --name "確定"
  python uia_control.py toggle --hwnd 264916 --name "Run on start"
  python uia_control.py select --hwnd 264916 --name "Remote Terminal"

All actions print a JSON line: {"ok": bool, ...}. Enter is never pressed unless
you pass --enter to `set`.
"""
import argparse, ctypes, json, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8")
user32 = ctypes.windll.user32


def enum_windows(title_contains=None, class_name=None):
    """Return list of (hwnd, title, class) for visible top-level windows."""
    results = []
    proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        title = buf.value
        cls = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, cls, 256)
        klass = cls.value
        if title_contains and title_contains not in title:
            return True
        if class_name and klass != class_name:
            return True
        if not title:
            return True
        results.append((hwnd, title, klass))
        return True

    user32.EnumWindows(proc(_cb), 0)
    return results


def connect(hwnd):
    from pywinauto.application import Application
    app = Application(backend="uia").connect(handle=int(hwnd))
    return app.window(handle=int(hwnd))


def find_element(win, auto_id=None, name=None, name_contains=None, control_type=None):
    """Return first matching descendant. Uses cheap element_info filtering to
    disambiguate controls that share an AutomationId (address bar vs search)."""
    for e in win.descendants(control_type=control_type) if control_type else win.descendants():
        info = e.element_info
        nm = info.name or ""
        if auto_id and info.automation_id != auto_id:
            continue
        if name and nm != name:
            continue
        if name_contains and name_contains not in nm:
            continue
        return e
    return None


def value_of(elem):
    """Read a control's value straight off the UIA ValuePattern."""
    try:
        return elem.get_value()
    except Exception:
        try:
            return elem.legacy_properties().get("Value", "")
        except Exception:
            return None


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)

    po = sub.add_parser("open")
    po.add_argument("--path", required=True)
    po.add_argument("--args", default="")
    po.add_argument("--wait", type=float, default=2.5)

    pf = sub.add_parser("find")
    pf.add_argument("--title-contains", required=True)
    pf.add_argument("--class", dest="class_name", default=None)

    pt = sub.add_parser("tree")
    pt.add_argument("--hwnd", required=True)
    pt.add_argument("--depth", type=int, default=4)
    pt.add_argument("--grep", default=None)

    for act in ("get", "set", "invoke", "toggle", "select", "click-input"):
        sp = sub.add_parser(act)
        sp.add_argument("--hwnd", required=True)
        sp.add_argument("--auto-id", default=None)
        sp.add_argument("--name", default=None)
        sp.add_argument("--name-contains", default=None)
        sp.add_argument("--control-type", default=None)
        if act == "set":
            sp.add_argument("--text", required=True)
            sp.add_argument("--enter", action="store_true")

    a = p.parse_args()

    if a.action == "open":
        cmd = [a.path] + ([a.args] if a.args else [])
        subprocess.Popen(cmd)
        time.sleep(a.wait)
        print(json.dumps({"ok": True, "opened": cmd}, ensure_ascii=False))
        return

    if a.action == "find":
        hits = enum_windows(a.title_contains, a.class_name)
        print(json.dumps(
            {"ok": bool(hits),
             "windows": [{"hwnd": h, "title": t, "class": c} for h, t, c in hits]},
            ensure_ascii=False))
        return

    win = connect(a.hwnd)

    if a.action == "tree":
        out = []
        for e in win.descendants():
            info = e.element_info
            nm = info.name or ""
            if a.grep and a.grep not in nm and a.grep not in (info.automation_id or ""):
                continue
            out.append({"control_type": info.control_type,
                        "name": nm,
                        "auto_id": info.automation_id})
        print(json.dumps({"ok": True, "count": len(out), "elements": out[:200]},
                         ensure_ascii=False))
        return

    elem = find_element(win, a.auto_id, a.name, a.name_contains, a.control_type)
    if elem is None:
        print(json.dumps({"ok": False, "error": "element not found"}, ensure_ascii=False))
        sys.exit(1)

    ename = elem.element_info.name

    if a.action == "get":
        print(json.dumps({"ok": True, "name": ename, "value": value_of(elem)},
                         ensure_ascii=False))
    elif a.action == "set":
        elem.set_edit_text("")              # clear first (some Edits append)
        elem.set_edit_text(a.text)          # ValuePattern.SetValue, background
        if a.enter:
            elem.type_keys("{ENTER}")
        time.sleep(0.2)
        v = value_of(elem)
        print(json.dumps({"ok": v == a.text, "name": ename, "value": v,
                          "enter": a.enter}, ensure_ascii=False))
    elif a.action == "invoke":
        elem.invoke()                       # InvokePattern, background
        print(json.dumps({"ok": True, "invoked": ename}, ensure_ascii=False))
    elif a.action == "toggle":
        elem.toggle()                       # TogglePattern, background
        print(json.dumps({"ok": True, "toggled": ename}, ensure_ascii=False))
    elif a.action == "select":
        elem.select()                       # SelectionItemPattern, background
        print(json.dumps({"ok": True, "selected": ename}, ensure_ascii=False))
    elif a.action == "click-input":
        elem.click_input()                  # REAL mouse -- steals cursor
        print(json.dumps({"ok": True, "clicked_input": ename,
                          "note": "moved real mouse"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
