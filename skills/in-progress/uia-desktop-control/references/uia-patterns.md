# UIA Patterns & Gotchas

Reference for `uia-desktop-control`. Read when a selector fails, a shared
AutomationId is ambiguous, or output looks like mojibake.

## Why background actions beat coordinate clicks

`pywinauto` UIAutomation wrappers map to UIA control patterns:

| Action | Pattern | Physical input? |
|---|---|---|
| `.invoke()` | InvokePattern | no |
| `.select()` | SelectionItemPattern | no |
| `.toggle()` | TogglePattern | no |
| `.set_edit_text()` | ValuePattern.SetValue | no |
| `.get_value()` | ValuePattern.Value (read) | no |
| `.click_input()` / `.type_keys()` | real SendInput | **yes — moves cursor** |

Background actions target the control directly by identity (AutomationId / Name /
ControlType), so they are immune to the two failure modes of coordinate clicks:

1. **Ultrawide / high-DPI drift** — on a 21:9 6880px-wide desktop, downscaled
   screenshot coordinates multiplied back up land a few px off and miss.
2. **Focus theft** — SendInput fights the user for the mouse; if focus shifts
   mid-action, keystrokes land in the wrong window.

## Fast window lookup

Do not call `Desktop(backend="uia").windows()` on a busy machine; enumerating
every top-level UIA element is slow and can hang. Use Win32 `EnumWindows` to get
an HWND by title/class, then `Application(backend="uia").connect(handle=hwnd)`
scoped to that one window. `scripts/uia_control.py` does this in `enum_windows()`.

Get a window's class name with the `tree`/`find` output or Inspect.exe; common
ones: Explorer = `CabinetWClass`.

## Disambiguating shared AutomationIds

Windows 11 File Explorer exposes **two** `Edit` controls with
`AutomationId == "TextBox"`: the address bar and the search box. Filtering by
`--auto-id TextBox` alone raises `ElementAmbiguousError`. Add a Name filter:

```
--auto-id TextBox --name-contains 搜尋      # search box (zh-TW)
```

The search box Name is ` 搜尋 <drive>` with a **leading space**, so
`startswith("搜尋")` misses it — use substring (`--name-contains`), which the
script does.

## Stale HWND / drifting Name

Actions that change a window's title (running a search, navigating a folder,
opening a dialog) also change child control Names. A previously captured HWND may
then return `element not found`, or `find` may return several windows for the same
drive (one fresh, one showing search results). Re-run `find` and pick the fresh
window before continuing.

## Append vs clear on set

Some Edit controls append via `ValuePattern.SetValue` instead of replacing. The
`set` action clears with `set_edit_text("")` before writing so the readback
equals the requested text. If `ok:false` with a value that is your text plus
leftover characters, a stale value was present — re-run `set`.

## CJK / encoding

The script calls `sys.stdout.reconfigure(encoding="utf-8")` and emits
`ensure_ascii=False` JSON. When running through PowerShell, prefix with
`chcp 65001 | Out-Null` so Chinese in the JSON is not mojibaked. Window *titles*
printed by `find` may still show mojibake in some consoles even when the control
values are correct — trust the `value`/`name` fields, act on the HWND.

## Discovering selectors

When you do not know a control's identity:

```
python scripts/uia_control.py tree --hwnd <h> --grep <keyword>
```

lists matching descendants with `control_type`, `name`, `auto_id`. Pick the most
stable identifier (AutomationId if unique; otherwise Name + ControlType).
