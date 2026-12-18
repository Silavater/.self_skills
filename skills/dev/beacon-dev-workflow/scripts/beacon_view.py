#!/usr/bin/env python3
"""Render .beacon/ as read-only progress pages for people: one HTML file per tab, see TABS.

Python 3.8+, standard library only. Run it from the skill folder after a Beacon step:

  python <skill>/scripts/beacon_view.py [--root PATH] [--out DIR]

By default it writes to <root>/.beacon/view/ (with a .gitignore that ignores the folder).
The pages are generated from the Markdown every time: never edit them, and agents should
not read them back, because the Markdown is shorter and is the authority. No JavaScript
and no external resources, so they open from disk.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

sys.dont_write_bytecode = True  # keep the skill folder free of __pycache__
from beacon_state import HEADING, BeaconNotFound, clean, join_lines, load_state, read_text, shown, split_row  # noqa: E402

# (file, label, method). A new tab is one line here and one method that returns its body.
TABS = (
    ("index.html", "總覽", "overview"),
    ("history.html", "軌跡", "history"),
    ("events.html", "事件", "events"),
    ("parts.html", "PART", "parts"),
    ("backlog.html", "BACKLOG", "backlog"),
    ("talk.html", "溝通", "talk"),
)
RECENT_COLUMNS = 5  # finished steps on the overview's timeline; the history tab shows all of them
GAP_DAYS = 15  # longer pauses are written on the axis
BOX_ITEMS = 6  # longer lists on the timeline are folded
NEXT_ITEMS = 4
DONE_PARTS = 3  # more finished PARTs than this are folded into one line
OPEN_ITEMS = 8  # longer backlog groups start folded
STATUS_LENGTH = 28
SUMMARY_LENGTH = 240
DETAIL_LINES = 160  # a longer file ends its side panel with a link to the file
LIST_ITEM = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(?:\[([ xX])\]\s*)?(.*)$")
FIELD_LINE = re.compile(r"^(?:\*\*)?(?:[A-Za-z][\w /()-]{0,30}|[\u4e00-\u9fff]{1,10})(?:\*\*)?\s*[:：]")  # "Status: done" starts its own line
RULE = re.compile(r"^\s*(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$")
STATED = ("field", "status")  # dates somebody wrote down as the finish date; the rest are marked as guesses
# status -> (icon, label, css class)
STATUS = {
    "done": ("✓", "完成", "good"), "active": ("▶", "進行中", "accent"), "ready": ("◆", "可開工", "accent"),
    "designing": ("✎", "設計中", "accent"), "planned": ("○", "已規劃", "idle"), "blocked": ("■", "卡住", "critical"),
    "recovering": ("↻", "處理事故中", "serious"), "deferred": ("⏸", "延後", "idle"), "abandoned": ("✕", "已放棄", "idle"),
    "planning-only": ("✎", "只做規劃", "accent"), "open": ("!", "未結", "critical"), "resolved": ("✓", "已解決", "good"),
    "triage": ("○", "待分類", "idle"), "observing": ("◎", "觀察中", "warning"), "promoted": ("→", "已排入", "accent"),
    "dropped": ("✕", "不做", "idle"), "passed": ("✓", "通過", "good"), "failed": ("✕", "失敗", "critical"),
    "warning": ("!", "沒有自動檢查", "warning"),
}
TAGS = {"decision": "決策", "approval": "核准", "manual-qa": "驗收", "input": "提供"}
KINDS = {
    "slice-done": ("✓", "SLICE 完成", "good"), "part-done": ("★", "PART 完成", "good"),
    "slice-stopped": ("⏸", "SLICE 停下", "idle"),
    "incident-open": ("!", "事故開啟", "critical"), "incident-resolved": ("✓", "事故解決", "good"),
    "backlog-raised": ("＋", "BACKLOG", "idle"),
}
PROGRESS = ("slice-done", "part-done")
BACKLOG_OPEN = ("triage", "observing", "promoted", "deferred")
WEEKDAYS = "一二三四五六日"
LINK = r"\[([^\]]+)\]\([^)\s]+\)"

CSS = """
:root{color-scheme:dark light;--page:#0b1020;--surface:#111827;--raised:#172033;--line:#263147;--axis:#64748b;--ink:#e5e7eb;--muted:#94a3b8;
--accent:#60a5fa;--good:#34d399;--warning:#fbbf24;--serious:#fb923c;--critical:#f87171;--idle:#94a3b8;--track:#1e3a5f;--attention:#2b2410}
@media (prefers-color-scheme:light){:root{--page:#f6f7fb;--surface:#fff;--raised:#f1f5f9;--line:#dfe5ee;--axis:#7c8aa0;--ink:#1f2937;--muted:#586577;
--accent:#2563eb;--good:#0a8a3a;--warning:#b45309;--serious:#c2410c;--critical:#dc2626;--idle:#64748b;--track:#dbeafe;--attention:#fff7e6}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);line-height:1.6;
font-family:system-ui,"Segoe UI","Noto Sans TC","Microsoft JhengHei",sans-serif;font-size:15px}
main{max-width:1560px;margin:0 auto;padding:24px 16px 56px}a{color:var(--accent);text-underline-offset:2px}
h1{font-size:24px;margin:0;line-height:1.3}h2{font-size:17px;margin:0 0 12px}h3{font-size:14px;margin:16px 0 6px;color:var(--muted);font-weight:600}
p{margin:0}code{font-family:ui-monospace,Consolas,monospace;font-size:.92em;background:var(--raised);padding:1px 5px;border-radius:4px}
.muted{color:var(--muted)}.small{font-size:13px}.num{font-variant-numeric:tabular-nums}h2 .small{font-weight:400}
header{display:flex;flex-wrap:wrap;gap:8px 24px;align-items:center;justify-content:space-between;margin-bottom:14px}
nav{display:flex;flex-wrap:wrap;gap:4px;border-bottom:1px solid var(--line);margin-bottom:16px}
nav a{padding:7px 14px;border:1px solid transparent;border-bottom:0;border-radius:8px 8px 0 0;color:var(--muted);text-decoration:none}nav a:hover{color:var(--ink)}
nav a[aria-current]{background:var(--surface);border-color:var(--line);color:var(--ink);font-weight:600;margin-bottom:-1px}
nav b{font-size:12px;font-weight:600;margin-left:4px;padding:0 7px;border-radius:999px;background:var(--raised);border:1px solid var(--line)}
nav b.alert{color:var(--warning);border-color:var(--warning)}nav b.danger{color:var(--critical);border-color:var(--critical)}
.goal{max-width:120ch;margin-bottom:14px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:16px}.slim{padding:10px 18px}
.attention{background:var(--attention);border-color:var(--warning)}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 16px}
.status{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-size:13px}
.status i{font-style:normal;display:inline-flex;width:18px;height:18px;border-radius:50%;align-items:center;justify-content:center;font-size:11px;border:1.5px solid currentColor}
.good{color:var(--good)}.accent{color:var(--accent)}.warning{color:var(--warning)}.serious{color:var(--serious)}.critical{color:var(--critical)}.idle{color:var(--idle)}
.status span{color:var(--ink)}.status.unknown i{border-style:dashed}
.chip{display:inline-block;border:1px solid var(--line);border-radius:6px;padding:0 7px;font-size:12px;font-weight:400;color:var(--muted);background:var(--raised)}
ul.plain{list-style:none;margin:0;padding:0}ul.plain>li{padding:8px 0;border-top:1px solid var(--line)}ul.plain>li:first-child{border-top:0;padding-top:0}
.row{display:grid;grid-template-columns:22px minmax(0,1fr) auto;gap:4px 10px;align-items:start}.row.two{grid-template-columns:minmax(0,1fr) auto}
.meter{height:8px;border-radius:4px;background:var(--track);overflow:hidden}.meter>span{display:block;height:100%;border-radius:4px;background:var(--accent)}
.progress{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:center;margin-top:6px}
.part{padding:12px 0;border-top:1px solid var(--line)}.part:first-of-type{border-top:0;padding-top:0}.part.current{border-left:3px solid var(--accent);margin-left:-18px;padding-left:15px}
.part h3{margin:0;font-size:15px;color:var(--ink);overflow-wrap:anywhere}.clamp{display:-webkit-box;-webkit-line-clamp:var(--lines,2);-webkit-box-orient:vertical;overflow:hidden}
details>summary{cursor:pointer;color:var(--muted);font-size:13px}details>summary:hover{color:var(--ink)}.part details{margin-top:8px}details>ul.plain{margin-top:8px}
ul.slices{margin-top:6px}ul.slices>li{display:grid;grid-template-columns:18px 72px minmax(0,1fr) auto;gap:0 8px;padding:3px 0;border:0;font-size:14px}
.slices span{overflow-wrap:anywhere}.folded{padding-bottom:12px;border-bottom:1px solid var(--line);margin-bottom:12px}.folded>.part:first-of-type{padding-top:12px}
.day{display:grid;grid-template-columns:96px minmax(0,1fr);gap:4px 14px;padding:8px 0;border-top:1px solid var(--line)}.day:first-of-type{border-top:0}.day>.small{white-space:nowrap}
.event{display:grid;grid-template-columns:22px minmax(0,1fr);gap:0 8px;padding:2px 0}.event>span{overflow-wrap:anywhere}
.flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,520px),1fr));gap:0 36px;align-items:start}
.flow>.part:first-of-type,ul.flow.plain>li:first-child{border-top:1px solid var(--line);padding-top:12px}ul.flow.plain>li{padding:12px 0}
.checks{margin:6px 0 0;padding-left:0;list-style:none}.checks li{font-size:14px}.checks .off{color:var(--muted)}
footer{color:var(--muted);font-size:13px;margin-top:24px}.part h3 a{color:inherit;text-decoration-color:var(--axis)}
/* Side panels: every page carries the details it links to; :target shows one, "#close" hides it again. */
.detail{display:none}.detail:target{display:block;position:fixed;top:0;right:0;bottom:0;width:min(640px,94vw);overflow-y:auto;z-index:30;
background:var(--surface);border-left:1px solid var(--line);box-shadow:-18px 0 40px rgba(0,0,0,.5);padding:0 24px 48px}
@media (prefers-color-scheme:light){.detail:target{box-shadow:-18px 0 40px rgba(15,23,42,.18)}}
.detail-head{position:sticky;top:0;z-index:1;background:var(--surface);padding:16px 0 10px;margin-bottom:14px;border-bottom:1px solid var(--line)}
.detail-head h2{margin:2px 0 6px;font-size:19px}.close{float:right;margin:-4px -8px 0 12px;padding:2px 9px;border-radius:6px;font-size:18px;line-height:1.4;color:var(--muted);text-decoration:none}
.close:hover{background:var(--raised);color:var(--ink)}.detail h3{font-size:14px;margin:16px 0 6px;color:var(--muted)}
.md{font-size:14px;overflow-wrap:anywhere}.md>*{margin:0 0 8px}.md h3,.md h4,.md h5,.md h6{margin:16px 0 6px;color:var(--ink)}.md h3{font-size:16px}.md h4{font-size:15px}.md h5,.md h6{font-size:14px;color:var(--muted)}
.md .li{display:grid;grid-template-columns:16px minmax(0,1fr);gap:0 4px;margin:0 0 3px calc(var(--d) * 18px)}.md blockquote{padding:2px 12px;border-left:3px solid var(--line);color:var(--muted)}
.md pre{padding:8px 10px;background:var(--raised);border-radius:6px;overflow-x:auto;font-size:12px;line-height:1.5}.md pre code{background:none;padding:0}
.md .table{overflow-x:auto}.md table{border-collapse:collapse;font-size:13px}.md th,.md td{border:1px solid var(--line);padding:3px 8px;text-align:left;vertical-align:top}.md th{background:var(--raised)}
.md hr{border:0;border-top:1px solid var(--line);margin:12px 0}
/* Timeline: each step is a box above the axis, its mark, and a box below. The scroller runs right to left so that it opens at the newest end. */
.line{overflow-x:auto;direction:rtl;scrollbar-width:thin;padding-bottom:8px}.line:focus-visible{outline:2px solid var(--accent);outline-offset:4px}
.line ol{direction:ltr;display:grid;grid-auto-flow:column;grid-template-rows:1fr 24px auto;width:max-content;min-width:100%;margin:0;padding:0;list-style:none}
.line ol.lanes-on{grid-template-columns:max-content}.line li.step{display:contents}.up,.down{contain:inline-size;min-width:200px;display:flex;flex-direction:column;padding-right:12px}.up{justify-content:flex-end}
.up:not(:empty)::after,.down:not(:empty)::before{content:"";width:2px;height:16px;margin-left:19px;background:var(--axis)}.up:not(:empty)::after{margin-bottom:-5px}.down:not(:empty)::before{margin-top:-5px}
.at{position:relative;font-size:13px;white-space:nowrap;color:var(--muted)}.at::before{content:"";position:absolute;left:0;right:0;top:11px;border-top:2px solid var(--axis)}
.at i{position:absolute;left:11px;top:3px;width:18px;height:18px;border-radius:50%;background:currentColor;box-shadow:0 0 0 3px var(--surface);font-style:normal;font-size:11px;line-height:18px;text-align:center}
.at i::after{content:attr(data-icon);color:var(--surface);font-weight:700}.at span{position:relative;z-index:1;display:inline-block;margin-left:34px;padding:0 8px;background:var(--surface)}
.box{background:var(--raised);border:1px solid var(--line);border-radius:8px;padding:8px 11px;font-size:13px;line-height:1.5}.box>b{display:block;overflow-wrap:anywhere}.box .chip{font-size:11px}
.box.alert{border-color:var(--critical)}.mini{list-style:none;margin:3px 0 0;padding:0}.mini li{display:grid;grid-template-columns:15px minmax(0,1fr);gap:0 5px;padding:1px 0}.mini .text{overflow-wrap:anywhere;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.box a{color:inherit;text-decoration-color:var(--axis)}.box details{margin-top:2px}.box+.box{margin-top:8px}
.now .up,.now .down{min-width:280px}.now .box{border-color:var(--accent);background:var(--surface);border-width:2px}.now .down .box{border-color:var(--warning)}.now .down .alert{border-color:var(--critical)}
.now .at{color:var(--ink);font-weight:600}.now .at i{left:9px;top:1px;width:22px;height:22px;line-height:22px}.now .at::before{right:auto;width:20px}.now .at::after,.next .at::before{content:"";position:absolute;left:20px;right:0;top:11px;border-top:2px dashed var(--axis)}
.next .up{min-width:224px}.next .at::before{left:0}.next .box{background:none;border:1px dashed var(--axis)}.next .at i{background:var(--surface);border:2px solid var(--axis)}.next .up:not(:empty)::after{background:none;border-left:2px dashed var(--axis)}
.gap .up,.gap .down{min-width:0;padding:0}.gap .at::before{border-top-style:dotted}.gap .at span{margin:0 14px}
.lanes>div{position:sticky;left:0;z-index:2;background:linear-gradient(90deg,var(--surface) 70%,transparent);padding-right:20px}.lanes .up,.lanes .down{contain:none;min-width:0;justify-content:center}.lanes .up::after,.lanes .down::before,.lanes .at::before{display:none!important}
.lanes span{writing-mode:vertical-rl;letter-spacing:3px;font-size:13px;color:var(--muted);background:var(--raised);border:1px solid var(--line);border-radius:999px;padding:12px 4px 9px}.lanes .down{justify-content:flex-start;padding-top:8px}
@media (max-width:820px){.grid{grid-template-columns:minmax(0,1fr)}nav a{padding:7px 9px}.line{direction:ltr;overflow:visible}.line ol{display:flex;flex-direction:column;width:auto}.lanes,.line .at::before,.line .at::after{display:none!important}
.line li.step{display:flex;flex-direction:column;order:var(--turn);border-left:2px solid var(--axis);margin-left:8px;padding:0 0 16px 12px}.line li.next{border-left-style:dashed}.line .at{order:-1;margin:0 0 6px -22px}
.line .up,.line .down{contain:none;min-width:0;padding:0}.line .up::after,.line .down::before{display:none}.line .down:not(:empty){margin-top:8px}.line .gap .at span{margin-left:22px}}
"""


def esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def inline(text: str) -> str:
    """Escape, then show `code`, **bold** and ~~struck~~ text; links keep only their text."""
    codes: list = []

    def keep(match):  # code is set aside, so marks inside it stay as they are
        codes.append(f"<code>{esc(match.group(1))}</code>")
        return f"\0{len(codes) - 1}\0"

    safe = re.sub(r"`([^`]+)`", keep, (text or "").replace("\0", ""))
    safe = esc(re.sub(LINK, r"\1", safe))
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
    safe = re.sub(r"~~(.+?)~~", r"<s>\1</s>", safe)
    return re.sub(r"\0(\d+)\0", lambda match: codes[int(match.group(1))], safe)


def plain(text: str) -> str:
    """Escaped words without marks, for attributes."""
    return esc(clean(re.sub(LINK, r"\1", text or "")))


def shorten(text: str, limit: int = SUMMARY_LENGTH) -> str:
    return text if len(text) <= limit else shown(text[:limit]) + "…"


def status_badge(keyword, raw: str = "") -> str:
    if keyword in STATUS:
        icon, label, css = STATUS[keyword]
        title = f' title="{esc(raw)}"' if raw and raw.strip().lower() != keyword else ""
        return f'<span class="status {css}"{title}><i aria-hidden="true">{icon}</i><span>{esc(label)}</span></span>'
    text = raw or "未標示"
    cut = text if len(text) <= STATUS_LENGTH else text[:STATUS_LENGTH] + "…"
    return f'<span class="status idle unknown" title="{esc(text)}"><i aria-hidden="true">?</i><span>{esc(cut)}</span></span>'


def status_icon(keyword) -> str:
    icon, label, css = STATUS.get(keyword, ("?", "未標示", "idle"))
    return f'<span class="{css}" title="{label}">{icon}</span>'


def meter(done: int, total: int, label: str) -> str:
    if not total:
        return ""
    percent = round(100 * done / total)
    return (f'<div class="progress"><div class="meter" role="meter" aria-label="{esc(label)}" aria-valuemin="0" '
            f'aria-valuemax="{total}" aria-valuenow="{done}"><span style="width:{percent}%"></span></div>'
            f'<span class="small num muted">{done}/{total}</span></div>')


def card(title: str, body: str, css: str = "") -> str:
    """`title` and `body` are HTML."""
    return f'<section class="card{" " + css if css else ""}"><h2>{title}</h2>{body}</section>'


def folded_list(rows: list, limit: int = BOX_ITEMS) -> str:
    """The first rows of a timeline box; the rest opens on click, unless it is only one."""
    limit = len(rows) if len(rows) == limit + 1 else limit
    listing = f'<ul class="mini">{"".join(rows[:limit])}</ul>' if rows else ""
    if len(rows) > limit:
        listing += f'<details><summary>還有 {len(rows) - limit} 個</summary><ul class="mini">{"".join(rows[limit:])}</ul></details>'
    return listing


def list_row(icon: str, text: str, full: str = "") -> str:
    """One line of a timeline box. Long text is cut after two lines; `full` is its plain text for the tooltip."""
    tooltip = f' title="{plain(full)}"' if full else ""
    return f'<li>{icon}<span class="text"{tooltip}>{text}</span></li>'


def day_of(text):
    try:
        return datetime.date.fromisoformat(text) if text else None
    except ValueError:  # looks like a date, but is not one
        return None


def markdown(text: str) -> str:
    """HTML for a Markdown excerpt. Every piece of text is escaped; only the structure is kept:
    headings, paragraphs, lists with check boxes, quotes, tables, code blocks and rules."""
    out: list = []
    block: dict = {"kind": None, "lines": []}

    def flush():
        kind, lines = block["kind"], block["lines"]
        if kind == "p":
            pieces: list = []
            for line in lines:
                if FIELD_LINE.match(line) or not pieces:
                    pieces.append([])
                pieces[-1].append(line)
            out.append(f'<p>{"<br>".join(inline(join_lines(piece)) for piece in pieces)}</p>')
        elif kind == "quote":
            out.append(f"<blockquote>{inline(join_lines(lines))}</blockquote>")
        elif kind == "item":
            out.append(f'<div class="li" style="--d:{block["depth"]}"><span aria-hidden="true">{block["box"]}</span>'
                       f"<span>{inline(join_lines(lines))}</span></div>")
        elif kind == "code":
            out.append(f"<pre><code>{esc(chr(10).join(lines))}</code></pre>")
        elif kind == "table":
            head = len(lines) > 1 and "-" in lines[1] and re.fullmatch(r"[\s|:-]+", lines[1])
            rows = [split_row(line) for line in (lines[:1] + lines[2:] if head else lines)]
            cells = ["".join(f"<{'th' if head and number == 0 else 'td'}>{inline(cell)}</{'th' if head and number == 0 else 'td'}>" for cell in row)
                     for number, row in enumerate(rows)]
            out.append(f'<div class="table"><table>{"".join(f"<tr>{row}</tr>" for row in cells)}</table></div>')
        block.update(kind=None, lines=[])

    for line in text.split("\n"):
        stripped = line.strip()
        if block["kind"] == "code":
            if stripped.startswith("```"):
                flush()
            else:
                block["lines"].append(line)
            continue
        if stripped.startswith("```"):
            flush()
            block["kind"] = "code"
        elif not stripped:
            flush()
        elif stripped.startswith("|"):
            if block["kind"] != "table":
                flush()
                block["kind"] = "table"
            block["lines"].append(stripped)
        elif HEADING.match(line):
            flush()
            heading = HEADING.match(line)
            level = min(6, len(heading.group(1)) + 2)
            out.append(f"<h{level}>{inline(heading.group(2))}</h{level}>")
        elif RULE.match(line):
            flush()
            out.append("<hr>")
        elif stripped.startswith(">"):
            if block["kind"] != "quote":
                flush()
                block["kind"] = "quote"
            block["lines"].append(re.sub(r"^(?:>\s?)+", "", stripped))
        elif LIST_ITEM.match(line):
            item = LIST_ITEM.match(line)
            flush()
            box = {"x": "☑", "X": "☑", " ": "☐"}.get(item.group(2) or "", "•")
            block.update(kind="item", lines=[item.group(3)], depth=len(item.group(1).expandtabs(4)) // 2, box=box)
        elif block["kind"] in ("p", "quote", "item"):  # a wrapped line
            block["lines"].append(stripped)
        else:
            block.update(kind="p", lines=[stripped])
    flush()
    return "".join(out)


class Page:
    def __init__(self, state: dict, out: Path, generated: datetime.datetime):
        self.state = state
        self.out = out
        self.root = Path(state["root"])
        self.generated = generated
        self.details: dict = {}  # side panels linked from the page being written
        self.files: dict = {}

    # --- frame ---------------------------------------------------------------

    def link(self, rel_path: str, label: str) -> str:
        """A link to a project file; `label` is HTML that is already escaped."""
        if not rel_path:
            return label
        target = self.root / rel_path
        try:
            href = quote(os.path.relpath(target, self.out).replace(os.sep, "/"))
        except ValueError:  # another drive on Windows
            href = target.as_uri()
        return f'<a href="{esc(href)}">{label}</a>'

    def document(self, file: str) -> str:
        state, current, stats = self.state, self.state["current"], self.state["stats"]
        label, method = next((label, method) for name, label, method in TABS if name == file)
        self.details = {}
        body = getattr(self, method)()
        panels = f'<aside aria-label="詳情">{"".join(self.details.values())}</aside>' if self.details else ""
        waiting = self.waiting_count()
        questions = sum(len(part["questions"]) for part in state["parts"])
        alerts = {"talk.html": " alert" if waiting else "", "events.html": " danger" if stats["openIncidents"] else ""}
        counts = {
            "history.html": len(state["timeline"]), "events.html": sum(e["kind"] not in PROGRESS for e in state["timeline"]),
            "parts.html": f'{stats["partsDone"]}/{stats["parts"]}',
            "backlog.html": sum(item["status"] in ("triage", "observing") for item in state["backlog"]), "talk.html": waiting + questions,
        }
        tabs = "".join(
            f'<a href="{name}"{" aria-current=page" if name == file else ""}>{esc(text)}'
            + (f'<b class="num{alerts.get(name, "")}">{counts[name]}</b>' if counts.get(name) else "") + "</a>"
            for name, text, _ in TABS
        )
        status = status_badge(current["status"], current["statusRaw"]) if current else status_badge(None, "沒有 CURRENT.md")
        return (
            '<!doctype html>\n<html lang="zh-Hant"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(state["name"])} · {esc(label)}</title><style>{CSS}</style></head><body><main>'
            f'<header><h1>{esc(state["name"])} <span class="chip">format {state["format"]}</span></h1>'
            f'<div class="small">{status} <span class="muted">· 產生於 {self.generated.strftime("%m/%d %H:%M")}</span></div></header>'
            f'<nav aria-label="分頁">{tabs}</nav>{body}'
            f'<footer>由 beacon_view.py 於 {self.generated.strftime("%Y-%m-%d %H:%M")} 從 <code>.beacon/</code> 的 Markdown 產生；'
            f"內容以 Markdown 為準，請勿手改這個檔案。</footer></main>{panels}</body></html>\n"
        )

    # --- tabs ----------------------------------------------------------------

    def overview(self) -> str:
        goal = f'<p class="goal muted clamp" title="{plain(self.state["goal"])}">{inline(self.state["goal"])}</p>' if self.state["goal"] else ""
        return (goal + self.waiting_card() + self.timeline_card(RECENT_COLUMNS)
                + f'<div class="grid"><div>{self.current_card()}{self.incidents_card()}</div><div>{self.parts_card()}</div></div>'
                + self.warnings_card())

    def history(self) -> str:
        return self.timeline_card() + self.by_month(self.state["timeline"])

    def events(self) -> str:
        happened = [event for event in self.state["timeline"] if event["kind"] not in PROGRESS]
        intro = '<p class="small muted" style="margin-bottom:14px">時間軸下方那一排：事故、BACKLOG 提出、停下的 SLICE。點標題看詳情。</p>'
        listing = self.by_month(happened) or card("事件", '<p class="muted">還沒有事故、BACKLOG 提出或停下的 SLICE。</p>')
        return intro + self.incidents_card() + listing

    def by_month(self, events: list) -> str:
        months: list = []
        for event in events:
            key = event["date"][:7] if event["date"] else None
            if not months or months[-1][0] != key:
                months.append((key, []))
            months[-1][1].append(event)
        return "".join(
            card(f'{f"{int(key[:4])} 年 {int(key[5:])} 月" if key else "日期不明"} <span class="small muted num">（{len(group)} 筆）</span>', self.days(group))
            for key, group in months
        )

    def parts(self) -> str:
        return self.parts_card(full=True)

    def backlog(self) -> str:
        return self.backlog_card()

    def talk(self) -> str:
        rows = [
            f'<li><div class="small">{self.part_link(part, esc(part["name"]))}</div>'
            + "".join(f'<div class="event"><span class="warning" aria-hidden="true">?</span><span>{inline(text)}</span></div>' for text in part["questions"]) + "</li>"
            for part in self.state["parts"] if part["questions"]
        ]
        body = f'<ul class="plain flow">{"".join(rows)}</ul>' if rows else '<p class="muted">沒有完成的 PART 都沒有待決問題。</p>'
        decided = self.state["decisions"]
        answers = "".join(
            f'<li class="row two"><div><span class="chip">{esc(TAGS.get(d["tag"], d["tag"]) or "回答")}</span> {inline(d["question"])}'
            f'<div style="margin-top:2px">→ <strong>{inline(d["answer"]) if d["answer"] else "（沒有寫下回答）"}</strong></div></div>'
            f'<span class="small muted">{self.day_label(d["date"])} · {self.file_link(d["path"], "出處")}</span></li>'
            for d in decided
        )
        return self.waiting_card() + card(
            f'還沒定案的問題 <span class="small muted num">（{sum(len(p["questions"]) for p in self.state["parts"])}）</span>',
            '<p class="small muted" style="margin-bottom:10px">來自各 PART 的 DESIGN「Open Questions」，只列還沒完成的 PART。</p>' + body
        ) + card(
            f'你回答過的 <span class="small muted num">（{len(decided)}）</span>',
            '<p class="small muted" style="margin-bottom:10px">CURRENT 與 done/ 封存檔裡打勾的 Waiting On User，最新的在前。</p>'
            + (f'<ul class="plain">{answers}</ul>' if answers else '<p class="muted">還沒有紀錄。</p>'))

    # --- what waits on the user ------------------------------------------------

    def waiting_items(self) -> list:
        items, current = [], self.state["current"]
        if current:
            for entry in current["waiting"]:
                items.append((TAGS.get(entry["tag"], entry["tag"]), inline(entry["text"])))
        for incident in self.state["incidents"]:
            if incident["status"] not in ("resolved", "abandoned") and incident["approval"]:
                items.append(("核准", f'事故「{inline(incident["title"])}」：{inline(incident["approval"])} {self.incident_link(incident, "看事故")}'))
        return items

    def waiting_count(self) -> int:
        current = self.state["current"]
        return len(current["waiting"] if current else []) + sum(
            i["status"] not in ("resolved", "abandoned") and bool(i["approval"]) for i in self.state["incidents"])

    def waiting_card(self) -> str:
        current, items = self.state["current"], self.waiting_items()
        notes = ""
        if current and current["status"] in ("blocked", "recovering"):
            stated = re.sub(r"^\W*[A-Za-z-]+[\s—–:：,，;；-]*", "", current["statusRaw"])  # the words after "blocked"
            stated = re.sub(r"^[（(](.*)[）)]$", r"\1", stated)
            reasons = [inline(b) for b in current["blockers"]] or ([esc(stated)] if stated else [])
            notes = f'<div style="margin-top:8px">{status_badge(current["status"])}<ul class="checks">{"".join(f"<li>{r}</li>" for r in reasons)}</ul></div>'
        if not items and not notes:
            if current and not current["hasWaiting"]:
                return ('<section class="card slim muted">CURRENT 沒有「Waiting On User」區塊，'
                        "所以這裡看不出有沒有事情在等你。</section>")
            return ('<section class="card slim"><span class="status good"><i aria-hidden="true">✓</i>'
                    "<span>目前沒有等你處理的事</span></span></section>")
        rows = "".join(
            f'<li class="row"><span class="status warning"><i aria-hidden="true">!</i></span><div>{text}</div><span class="chip">{esc(tag or "待處理")}</span></li>'
            for tag, text in items
        )
        listing = f'<ul class="plain">{rows}</ul>' if rows else ""
        return card(f'等你處理 <span class="num">（{len(items)}）</span>' if items else "目前停在這裡", listing + notes, "attention")

    # --- timeline --------------------------------------------------------------

    def columns(self) -> list:
        """Finished steps, oldest first: one per day and PART, plus the days on which only something else happened."""
        order = {part["key"]: number for number, part in enumerate(self.state["parts"])}
        found: dict = {}

        def place(column):
            return order.get(column[1], len(order))

        events = self.state["timeline"][::-1]
        for event in events:
            if event["kind"] in PROGRESS:
                found.setdefault((event["date"], event["part"]), ([], []))[0].append(event)
        for event in events:
            if event["kind"] not in PROGRESS:
                same_day = sorted((key for key in found if key[0] == event["date"]), key=place)
                wanted = (event["date"], event["part"])
                key = wanted if wanted in found else same_day[0] if same_day else (event["date"], None)
                found.setdefault(key, ([], []))[1].append(event)
        return [{"date": key[0], "part": key[1], "done": found[key][0], "other": found[key][1]}
                for key in sorted(found, key=lambda key: (key[0] or "", place(key)))]

    def day_label(self, text) -> str:
        day = day_of(text)
        if not day:
            return esc(text) if text else "日期不明"
        year = "" if day.year == self.generated.year else f"{day.year}/"
        return f'<time datetime="{esc(text)}" class="num">{year}{day.month}/{day.day}（{WEEKDAYS[day.weekday()]}）</time>'

    def part_name(self, key) -> str:
        return next((part["name"] for part in self.state["parts"] if part["key"] == key), key or "")

    def guess(self, event: dict) -> str:
        return "" if event["source"] in STATED or not event["date"] else ' <span class="chip">日期推定</span>'

    def event_title(self, event: dict) -> str:
        return self.event_link(event, inline(event["title"])) + self.guess(event)

    # --- side panels -------------------------------------------------------------

    def detail(self, key: str, label: str, build) -> str:
        """A link that opens a side panel. Each panel is built once per page and placed at its end.
        `build` returns (kicker HTML, title as Markdown, meta HTML, source file, body HTML)."""
        name = "d-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
        if name not in self.details:
            self.details[name] = ""  # taken, in case the panel links to itself
            kicker, title, meta, path, body = build()
            source = self.link(path, "開啟原檔") if path else ""
            self.details[name] = (
                f'<section id="{name}" class="detail" role="dialog" aria-label="{plain(title)}"><div class="detail-head">'
                f'<a class="close" href="#close" title="關閉（也可以按上一頁）">✕</a><p class="small muted">{kicker}</p>'
                f'<h2>{inline(title)}</h2><p class="small">{" · ".join(x for x in (meta, source) if x)}</p></div>'
                f'{body or "<p class=muted>沒有更多內容。</p>"}</section>')
        return f'<a href="#{name}">{label}</a>'

    def excerpt(self, rel_path: str, lines=None) -> str:
        """A project file, or lines [start, end) of it, as HTML."""
        path = self.root / rel_path if rel_path else None
        if not path or not path.is_file():
            return ""
        if rel_path not in self.files:
            self.files[rel_path] = read_text(path).split("\n")
        chunk = self.files[rel_path][lines[0]:lines[1]] if lines else self.files[rel_path]
        more = len(chunk) - DETAIL_LINES
        note = f'<p class="small muted">……後面還有 {more} 行，{self.link(rel_path, "開啟原檔")}看全部。</p>' if more > 0 else ""
        return f'<div class="md">{markdown(chr(10).join(chunk[:DETAIL_LINES]))}{note}</div>'

    def event_link(self, event: dict, label: str) -> str:
        kind, lines = event["kind"], event.get("lines")
        part = next((p for p in self.state["parts"] if p["key"] == event["part"]), None)
        if kind == "part-done":
            return self.part_link(part, label) if part else label
        if kind == "backlog-raised":
            item = next((i for i in self.state["backlog"] if i["lines"] == lines), None)
            return self.backlog_link(item, label) if item else label
        if kind.startswith("incident"):
            incident = next((i for i in self.state["incidents"] if i["path"] == event["path"]), None)
            return self.incident_link(incident, label) if incident else label
        item = next((s for s in (part["slices"] if part else []) if s["id"] == event["slice"]), None)
        if item and lines and event["path"] == part["todo"]:  # finished in the TODO, never archived
            return self.slice_link(part, item, label)

        def build():
            where = "-".join(x for x in (event["part"], event["slice"]) if x)
            kicker = f'{esc(KINDS[kind][1])} · {esc(where)} · {self.day_label(event["date"])}{self.guess(event)}'
            return kicker, event["title"], status_badge(item["status"], item["statusRaw"]) if item else "", event["path"], self.excerpt(event["path"], lines)
        return self.detail(f'{event["path"]}#{lines}', label, build)

    def part_link(self, part: dict, label: str) -> str:
        def build():
            closing = next((e for e in self.state["timeline"] if e["kind"] == "part-done" and e["part"] == part["key"]), None)
            source = closing["path"] if closing and closing["path"] else part["design"]
            rows = "".join(f'<div class="event">{status_icon(s["status"])}<span><span class="muted num">{esc(s["id"])}</span> {inline(s["title"])}</span></div>'
                           for s in part["slices"])
            body = (f'<p>{inline(part["goal"])}</p>' if part["goal"] else "") + meter(sum(s["status"] == "done" for s in part["slices"]), len(part["slices"]), part["name"])
            body += f"<h3>SLICE</h3>{rows}" if rows else ""
            body += f'<h3>{"封存紀錄" if closing and closing["path"] else "設計"}</h3>{self.excerpt(source)}' if source else ""
            meta = status_badge(part["status"], part["statusRaw"]) + (f' · 完成 {self.day_label(closing["date"])}{self.guess(closing)}' if closing and closing["date"] else "")
            return "PART", part["name"], meta, source, body
        return self.detail(f'part:{part["key"]}', label, build)

    def slice_link(self, part: dict, item: dict, label: str) -> str:
        def build():
            meta = status_badge(item["status"], item["statusRaw"]) + (f' · {self.day_label(item["date"])}' if item["date"] else "")
            return f'SLICE · {esc(part["name"])} · {esc(item["id"])}', item["title"] or item["id"], meta, part["todo"], self.excerpt(part["todo"], item["lines"])
        return self.detail(f'{part["todo"]}#{item["lines"]}', label, build)

    def slice_title(self, part: dict, item: dict) -> str:
        """The archive when there is one, else the TODO entry."""
        archived = next((e for e in self.state["timeline"] if e["kind"] in ("slice-done", "slice-stopped") and e["part"] == part["key"]
                         and e["slice"] == item["id"] and e["path"] != part["todo"]), None)
        label = inline(item["title"] or item["id"])
        return self.event_link(archived, label) if archived else self.slice_link(part, item, label)

    def backlog_link(self, item: dict, label: str) -> str:
        def build():
            meta = " · ".join(x for x in (status_badge(item["status"], item["statusRaw"]), esc(item["type"]),
                                          f'提出 {self.day_label(item["raised"])}' if item["raised"] else "") if x)
            return f'BACKLOG · {esc(item["id"] or "—")}', item["title"], meta, ".beacon/BACKLOG.md", self.excerpt(".beacon/BACKLOG.md", item["lines"])
        return self.detail(f'.beacon/BACKLOG.md#{item["lines"]}', label, build)

    def incident_link(self, incident: dict, label: str) -> str:
        def build():
            where = "-".join(x for x in (incident["part"], incident["slice"]) if x)
            dates = [f"開啟 {incident['opened']}" if incident["opened"] else "", f"解決 {incident['resolved']}" if incident["resolved"] else ""]
            meta = " · ".join(x for x in (status_badge(incident["status"], incident["statusRaw"]), *map(esc, dates)) if x)
            return f'事故{" · " + esc(where) if where else ""}', incident["title"], meta, incident["path"], self.excerpt(incident["path"])
        return self.detail(f'{incident["path"]}#None', label, build)

    def file_link(self, rel_path: str, label: str) -> str:
        def build():
            return "檔案", rel_path.replace(".beacon/", "", 1), "", rel_path, self.excerpt(rel_path)
        return self.detail(f"{rel_path}#None", label, build)

    def current_link(self, label: str) -> str:
        def build():
            current = self.state["current"]
            return "CURRENT", "目前的 CURRENT.md", status_badge(current["status"], current["statusRaw"]), ".beacon/CURRENT.md", self.excerpt(".beacon/CURRENT.md")
        return self.detail(".beacon/CURRENT.md#None", label, build) if self.state["current"] else label

    def past_step(self, column: dict) -> tuple:
        rows, closing = [], []  # the end of a PART is never folded away
        for event in column["done"]:
            icon, label, css = KINDS[event["kind"]]
            mark = f'<span class="{css}" aria-hidden="true">{icon}</span>'
            if event["kind"] == "part-done":
                closing.append(list_row(mark, self.event_link(event, f"<b>{label}</b>")))
            else:
                number = re.sub(r"^slice-", "", event["slice"] or "")
                rows.append(list_row(mark, f'<span class="muted num">{esc(number)}</span> {self.event_title(event)}', event["title"]))
        others = []
        for event in column["other"]:
            icon, label, css = KINDS[event["kind"]]
            others.append(list_row(f'<span class="{css}" aria-hidden="true">{icon}</span>', f'<span class="muted">{esc(label)}</span> {self.event_title(event)}', event["title"]))
        kinds = {event["kind"] for event in column["done"] + column["other"]}
        mark, css = (("!", "critical") if "incident-open" in kinds else ("★", "good") if "part-done" in kinds
                     else ("✓", "good") if "slice-done" in kinds else ("", "idle"))
        up = f'<div class="box"><b>{esc(self.part_name(column["part"]))}</b>{folded_list(rows)}{folded_list(closing)}</div>' if column["done"] else ""
        down = f'<div class="box{" alert" if "incident-open" in kinds else ""}">{folded_list(others)}</div>' if others else ""
        return "past", self.day_label(column["date"]), up, down, mark, css

    def focus(self):
        """(PART being worked on or prepared, True when a SLICE is under way)."""
        current, parts = self.state["current"], self.state["parts"]
        if current and current["part"] and current["status"] != "planning-only":
            found = next((part for part in parts if part["key"] == current["part"]), None)
            return found, True
        return next((part for part in parts if part["status"] in ("active", "designing")), None), False

    def now_step(self) -> tuple:
        current = self.state["current"]
        part, under_way = self.focus()
        title = self.current_title(part) if under_way else ""
        badge = status_badge(current["status"], current["statusRaw"]) if current else status_badge(None, "沒有 CURRENT.md")
        if under_way:
            name = " · ".join(x for x in (part["name"] if part else current["part"], current["slice"]) if x)
            body = f'<b>{self.current_link(esc(name))}</b>' + (f'<div style="font-size:15px;margin:2px 0 6px">{inline(title)}</div>' if title else "") + badge
            body += meter(sum(s["done"] for s in current["scope"]), len(current["scope"]), "範圍進度")
        else:
            body = f'<b>沒有進行中的 SLICE</b><div style="margin-top:4px">{badge}</div>' + (f'<div class="muted">準備中：{esc(part["name"])}</div>' if part else "")
        waiting, incidents = self.waiting_count(), self.state["stats"]["openIncidents"]
        notes = [list_row('<span class="warning" aria-hidden="true">!</span>', f'<a href="talk.html">等你處理 {waiting} 件</a>')] if waiting else []
        notes += [list_row('<span class="critical" aria-hidden="true">!</span>', f'<a href="events.html">未結事故 {incidents} 件</a>')] if incidents else []
        icon, _, css = STATUS.get(current["status"] if current else None, ("?", "", "accent"))
        day = self.generated
        return ("now", f"現在 {day.month}/{day.day}", f'<div class="box">{body}</div>', f'<div class="box{" alert" if incidents else ""}">{folded_list(notes)}</div>' if notes else "", icon, css)

    def next_step(self) -> list:
        """What is left: the rest of this PART next to the axis, later PARTs above it."""
        part, under_way = self.focus()
        boxes = []
        doing = self.state["current"]["slice"] if under_way else None
        left = [s for s in (part["slices"] if part else []) if s["id"] != doing and s["status"] not in ("done", "abandoned", None)]
        later = [p for wanted in (("active", "designing", "planned"), ("blocked", "deferred")) for p in self.state["parts"]
                 if p["status"] in wanted and p is not part]
        if later:
            rows = [list_row(status_icon(p["status"]), self.part_link(p, esc(p["name"])), p["goal"]) for p in later]
            boxes.append(f'<div class="box"><span class="muted">之後的 PART</span>{folded_list(rows, NEXT_ITEMS)}</div>')
        if left:
            rows = [list_row(status_icon(s["status"]), f'<span class="muted num">{esc(re.sub("^slice-", "", s["id"]))}</span> '
                             f'{self.slice_link(part, s, inline(s["title"] or s["id"]))}', s["title"]) for s in left]
            boxes.append(f'<div class="box"><b>{esc(part["name"])}</b>{folded_list(rows, NEXT_ITEMS)}</div>')
        return [("next", "接下來", "".join(boxes), "", "", "idle")] if boxes else []

    def timeline_card(self, limit: int | None = None) -> str:
        columns = self.columns()
        hidden = max(0, len(columns) - limit) if limit else 0
        steps, last = [], None

        def pause(until):
            days = (until - last).days if last and until else 0
            if days >= GAP_DAYS:
                steps.append(("gap", f"隔 {days} 天" if days < 60 else f"隔 {round(days / 30)} 個月", "", "", "", ""))

        if hidden:
            steps.append(("gap", f'<a href="history.html">← 更早的 {hidden} 格</a>', "", "", "", ""))
        for column in columns[hidden:]:
            day = day_of(column["date"])
            pause(day)
            last = day or last
            steps.append(self.past_step(column))
        pause(self.generated.date())
        now = len(steps)
        steps += [self.now_step(), *self.next_step()]
        items = []
        lanes = any(step[3] for step in steps)
        if lanes:
            items.append('<li class="step lanes" aria-hidden="true"><div class="up"><span>完成</span></div><div class="at"></div><div class="down"><span>事件</span></div></li>')
        for number, (kind, label, up, down, mark, css) in enumerate(steps):
            turn = 0 if number == now else now - number if number < now else number  # on a phone: now, then back in time, then what is next
            dot = "" if kind == "gap" else f'<i class="{css}" data-icon="{mark}" aria-hidden="true"></i>'
            items.append(f'<li class="step {kind}" style="--turn:{turn}"><div class="up">{up}</div><div class="at">{dot}<span>{label}</span></div><div class="down">{down}</div></li>')
        more = f' <span class="small">· <a href="history.html">全部 {len(self.state["timeline"])} 筆 →</a></span>' if limit and columns else ""
        return card(
            f"時間軸{more}",
            f'<p class="small muted" style="margin-bottom:10px">{"" if columns else "還沒有完成的紀錄。"}左邊是做完的，虛線後面還沒開始。只列有紀錄的日子，間隔不按比例。</p>'
            f'<div class="line" tabindex="0" role="region" aria-label="時間軸，可左右捲動"><ol{" class=lanes-on" if lanes else ""}>{"".join(items)}</ol></div>')

    def days(self, events: list) -> str:
        groups: list = []
        for event in events:
            if not groups or groups[-1][0] != event["date"]:
                groups.append((event["date"], []))
            groups[-1][1].append(event)
        rows = []
        for date, group in groups:
            lines = []
            for event in group:
                icon, label, css = KINDS[event["kind"]]
                where = "-".join(x for x in (event["part"], event["slice"]) if x) if event["kind"] != "part-done" else ""
                lines.append(f'<div class="event"><span class="{css}" aria-hidden="true">{icon}</span><span><span class="small muted">{esc(label)}'
                             f'{" · " + esc(where) if where else ""}</span> {self.event_title(event)}</span></div>')
            rows.append(f'<div class="day"><div class="small muted">{self.day_label(date)}</div><div>{"".join(lines)}</div></div>')
        return "".join(rows)

    # --- current work ----------------------------------------------------------

    def current_title(self, part) -> str:
        current = self.state["current"]
        item = next((s for s in (part["slices"] if part else []) if s["id"] == current["slice"]), None)
        if item and item["title"]:
            return item["title"]
        return current["sliceText"] if current["sliceText"].lower() != current["slice"] else ""

    def current_card(self) -> str:
        current = self.state["current"]
        part, under_way = self.focus()
        if not under_way:
            note = f'下一步：{esc(part["name"])}' if part else "目前沒有進行中的 SLICE。"
            badge = status_badge(current["status"] if current else None, current["statusRaw"] if current else "沒有 CURRENT.md")
            return card("目前進行", f'{badge}<p class="muted" style="margin-top:8px">{note}</p>')
        title = self.current_title(part)
        goal = current["goal"] or next((s["goal"] for s in (part["slices"] if part else []) if s["id"] == current["slice"]), "")
        blocks = [
            f'<p class="small muted">{esc(" · ".join(x for x in (part["name"] if part else current["part"], current["slice"]) if x))}</p>',
            f'<h3 style="color:var(--ink);font-size:17px;margin:4px 0 8px">{inline(title)}</h3>' if title else "",
            status_badge(current["status"], current["statusRaw"]),
            f'<p style="margin-top:8px">{inline(goal)}</p>' if goal else "",
        ]
        if current["scope"]:
            done = sum(s["done"] for s in current["scope"])
            lines = "".join(f'<li class="{"" if s["done"] else "off"}">{"☑" if s["done"] else "☐"} {inline(s["text"])}</li>' for s in current["scope"])
            blocks.append(f'<h3>範圍</h3>{meter(done, len(current["scope"]), "範圍進度")}<details{"" if len(current["scope"]) > 8 else " open"}>'
                          f'<summary>{len(current["scope"])} 項</summary><ul class="checks">{lines}</ul></details>')
        blocks.append("<h3>驗證</h3>" + self.result_line())
        manual = [m["item"] for m in (self.state["result"] or {}).get("manualQa", []) if isinstance(m, dict) and m.get("item")] or ([current["manualQa"]] if current["manualQa"] else [])
        if manual:
            blocks.append("<h3>手動驗收</h3><ul class=\"checks\">" + "".join(f"<li>☐ {inline(m)}</li>" for m in manual) + "</ul>")
        links = [self.link(part["design"], "設計") if part and part["design"] else "", self.link(part["todo"], "SLICE 清單") if part and part["todo"] else "",
                 self.link(".beacon/CURRENT.md", "CURRENT.md")]
        blocks.append('<p class="small" style="margin-top:14px">' + " · ".join(l for l in links if l) + "</p>")
        return card("目前進行", "".join(blocks))

    def result_line(self) -> str:
        result = self.state["result"]
        if not result:
            return '<p class="small muted">這個 SLICE 還沒有驗證紀錄</p>'
        commands = result.get("commands") or []
        failed = [c for c in commands if isinstance(c, dict) and c.get("status") != "passed"]
        when = str(result.get("ranAt", ""))[:16].replace("T", " ")
        detail = f'{len(commands)} 個指令' + (f'，{len(failed)} 個沒過：' + "、".join(f"<code>{esc(c.get('run', ''))[:80]}</code>" for c in failed) if failed else "")
        return f'<p class="small">{status_badge(result.get("status"))} <span class="muted">{esc(when)} · {detail}</span></p>'

    def incidents_card(self) -> str:
        rows = [
            f'<li class="row two"><div>{self.incident_link(i, inline(i["title"]))}<div class="small muted">'
            f'{esc(" · ".join(x for x in ("-".join(y for y in (i["part"], i["slice"]) if y), i["opened"] and "開啟 " + i["opened"]) if x))}</div></div>'
            f'{status_badge(i["status"], i["statusRaw"])}</li>'
            for i in self.state["incidents"] if i["status"] not in ("resolved", "abandoned")
        ]
        return card("未結事故", f'<ul class="plain">{"".join(rows)}</ul>') if rows else ""

    # --- PARTs -----------------------------------------------------------------

    def part_row(self, part: dict, active: bool, full: bool) -> str:
        slices = part["slices"]
        body = meter(sum(s["status"] == "done" for s in slices), len(slices), part["name"])
        if full:
            lines = "".join(
                f'<li>{status_icon(s["status"])}<span class="num small muted">{esc(s["id"])}</span><span>{self.slice_title(part, s)}</span>'
                f'<span class="small muted">{esc(STATUS[s["status"]][1] if s["status"] in STATUS else (s["statusRaw"] or "未標示")[:24])}'
                f'{" · " + esc(s["date"][5:].replace("-", "/")) if s["date"] else ""}</span></li>'
                for s in slices
            )
            body += f'<details{" open" if active or part["status"] != "done" else ""}><summary>{len(slices)} 個 SLICE</summary><ul class="plain slices">{lines}</ul></details>' if slices else ""
            links = [self.link(part["design"], "設計") if part["design"] else "", self.link(part["todo"], "SLICE 清單") if part["todo"] else ""]
            body += f'<p class="small" style="margin-top:6px">{" · ".join(l for l in links if l)}</p>' if any(links) else ""
        goal = f'<p class="small muted{"" if full else " clamp"}" style="--lines:1" title="{plain(part["goal"])}">{inline(part["goal"])}</p>' if part["goal"] else ""
        return (f'<div class="part{" current" if active else ""}"><div class="row two"><h3>{self.part_link(part, esc(part["name"]))}</h3>'
                f'{status_badge(part["status"], part["statusRaw"])}</div>{goal}{body}</div>')

    def parts_card(self, full: bool = False) -> str:
        parts, stats = self.state["parts"], self.state["stats"]
        active = (self.state["current"] or {}).get("part")
        finished = [p for p in parts if p["status"] == "done" and p["key"] != active]
        finished = finished if len(finished) > DONE_PARTS else []

        def listing(group):
            rows = "".join(self.part_row(p, p["key"] == active, full) for p in group)
            return f'<div class="flow">{rows}</div>' if full and rows else rows

        rows = listing([p for p in parts if not any(p is q for q in finished)])
        if finished:
            rows = f'<details class="folded"><summary>已完成的 PART（{len(finished)}）</summary>{listing(finished)}</details>' + rows
        more = "" if full else ' · <a href="parts.html">看每個 SLICE →</a>'
        return card(f'PART 進度 <span class="small muted num">{stats["partsDone"]}/{stats["parts"]} · SLICE {stats["slicesDone"]}/{stats["slices"]}{more}</span>',
                    rows or '<p class="muted">PLAN 裡還沒有 PART。</p>')

    # --- backlog and warnings --------------------------------------------------

    def backlog_card(self) -> str:
        backlog = self.state["backlog"]
        if not backlog:
            return card("BACKLOG", '<p class="muted">沒有 BACKLOG 條目。</p>')

        def rows(items):
            out = []
            for item in items:
                meta = [esc(item["type"])] if item["type"] else []
                if item["raised"]:
                    meta.append(f'提出 {esc(item["raised"][5:].replace("-", "/"))}' + (f'（{esc(item["raisedIn"])}）' if item["raisedIn"] else ""))
                if item["status"] == "observing":
                    meta.append("最後出現 " + (esc(item["lastSeen"]) if item["lastSeen"] else "尚無紀錄"))
                if item["escalate"]:
                    meta.append("升級條件：" + inline(item["escalate"]))
                if item["status"] is None:
                    meta.append("狀態：" + esc((item["statusRaw"] or "未標示")[:60]))
                out.append(f'<li><div><code>{esc(item["id"] or "—")}</code> <strong>{self.backlog_link(item, inline(item["title"]))}</strong></div>'
                           f'<div class="small muted">{" · ".join(meta)}</div>'
                           f'{"<div class=small>" + inline(shorten(item["summary"])) + "</div>" if item["summary"] else ""}</li>')
            return f'<ul class="plain flow">{"".join(out)}</ul>'

        blocks = []
        for status in (*BACKLOG_OPEN, None, "done", "dropped"):
            items = [i for i in backlog if i["status"] == status]
            if not items:
                continue
            label = STATUS[status][1] if status else "狀態未標示"
            opened = status in ("triage", "observing") and len(items) <= OPEN_ITEMS
            blocks.append(f'<details{" open" if opened else ""} style="margin-top:8px"><summary>{esc(label)}（{len(items)}）</summary>{rows(items)}</details>')
        return card("BACKLOG", f'{"".join(blocks)}<p class="small" style="margin-top:10px">{self.link(".beacon/BACKLOG.md", "BACKLOG.md")}</p>')

    def warnings_card(self) -> str:
        warnings = self.state["warnings"]
        if not warnings:
            return ""
        lines = "".join(f"<li>{self.warning_text(w)}</li>" for w in warnings[:200])
        rest = f'<li class="muted">……還有 {len(warnings) - 200} 條</li>' if len(warnings) > 200 else ""
        return card(f'格式提醒 <span class="small muted num">（{len(warnings)}）</span>',
                    '<p class="small muted">這些地方跟 Beacon 範本不一致，不影響使用；整理後頁面會更準確。</p>'
                    f'<details><summary>展開</summary><ul class="plain small">{lines}{rest}</ul></details>')

    def warning_text(self, w: dict) -> str:
        file = self.link(w["file"], esc(w["file"].replace(".beacon/", "", 1)))
        code = w["code"]
        if code == "unknown-status":
            return f'{file}：{esc(w["where"])} 的狀態「{esc(w["raw"][:80])}」不在標準用詞裡'
        if code == "current-mismatch":
            return f'{file}：還停在 {esc(w["where"])}，清單上它是「{esc(w["raw"][:80])}」'
        if code == "archived-not-done":
            return f'{file}：{esc(w["where"])} 已經封存到 done/，清單卻還寫「{esc(w["raw"][:80])}」'
        if code == "done-not-archived":
            return f'{file}：{esc(w["where"])} 標示完成，但 done/ 裡沒有它的封存檔'
        if code == "open-slice-in-done-part":
            return f'{file}：{esc(w["where"])} 還寫著「{esc(w["raw"][:80])}」，但它的 PART 已標示完成'
        if code == "part-not-in-plan":
            return f"{file}：有這個資料夾，但 PLAN 的表格沒有列"
        if code == "part-folder-missing":
            return f'{file}：{esc(w["where"])} 正在進行，但 parts/ 裡沒有資料夾'
        if code == "done-missing-completed":
            return f"{file}：封存檔開頭沒有 <code>Completed:</code> 日期"
        if code == "done-missing-completed-many":
            return f'{w["count"]} 份封存檔沒有 <code>Completed:</code> 日期'
        if code in ("current-long", "backlog-long"):
            return f'{file}：{w["lines"]} 行，超過建議的 {w["limit"]} 行'
        if code == "format-1":
            return f"{file or 'PLAN.md'}：沒有 <code>Beacon format: 2</code>，以 format 1 讀取（尚未遷移）"
        return f"{file}：{esc(code)}"


def write(path: Path, content: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def main(argv: list | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Render .beacon/ as read-only progress pages.")
    parser.add_argument("--root", default=".", help="project root that holds .beacon/ (default: current folder)")
    parser.add_argument("--out", help="output folder (default: <root>/.beacon/view)")
    args = parser.parse_args(argv)
    try:
        state = load_state(args.root)
    except BeaconNotFound as error:
        print(f"ERROR: {error}")
        return 2
    out = Path(args.out).resolve() if args.out else Path(state["root"]) / ".beacon" / "view"
    out.mkdir(parents=True, exist_ok=True)
    if not args.out and not (out / ".gitignore").exists():
        write(out / ".gitignore", "*\n")
    page = Page(state, out, datetime.datetime.now())
    for file, _, _ in TABS:
        write(out / file, page.document(file))
    stats = state["stats"]
    print(f"wrote {out / 'index.html'} and {len(TABS) - 1} more tabs")
    print(f"PART {stats['partsDone']}/{stats['parts']}, SLICE {stats['slicesDone']}/{stats['slices']}, "
          f"waiting on user {len(page.waiting_items())}, format warnings {len(state['warnings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
