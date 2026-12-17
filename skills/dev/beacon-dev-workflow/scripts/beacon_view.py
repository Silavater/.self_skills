#!/usr/bin/env python3
"""Render .beacon/ as a read-only progress page for people: index.html and history.html.

Python 3.8+, standard library only. Run it from the skill folder after a Beacon step:

  python <skill>/scripts/beacon_view.py [--root PATH] [--out DIR]

By default it writes to <root>/.beacon/view/ (with a .gitignore that ignores the folder).
The page is generated from the Markdown every time: never edit it, and agents should not
read it back, because the Markdown is shorter and is the authority. No JavaScript and no
external resources, so it opens from disk.
"""
from __future__ import annotations

import argparse
import datetime
import html
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

sys.dont_write_bytecode = True  # keep the skill folder free of __pycache__
from beacon_state import BeaconNotFound, clean, load_state, shown  # noqa: E402

RECENT_EVENTS = 15
DONE_PARTS = 3  # more finished PARTs than this are folded into one line
OPEN_ITEMS = 8  # longer backlog groups start folded
STATUS_LENGTH = 28
SUMMARY_LENGTH = 240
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
BACKLOG_OPEN = ("triage", "observing", "promoted", "deferred")
WEEKDAYS = "一二三四五六日"
LINK = r"\[([^\]]+)\]\([^)\s]+\)"

CSS = """
:root{color-scheme:dark light;--page:#0b1020;--surface:#111827;--raised:#172033;--line:#263147;--ink:#e5e7eb;--muted:#94a3b8;
--accent:#60a5fa;--good:#34d399;--warning:#fbbf24;--serious:#fb923c;--critical:#f87171;--idle:#94a3b8;--track:#1e3a5f;--attention:#2b2410}
@media (prefers-color-scheme:light){:root{--page:#f6f7fb;--surface:#fff;--raised:#f1f5f9;--line:#dfe5ee;--ink:#1f2937;--muted:#586577;
--accent:#2563eb;--good:#0a8a3a;--warning:#b45309;--serious:#c2410c;--critical:#dc2626;--idle:#64748b;--track:#dbeafe;--attention:#fff7e6}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);line-height:1.6;
font-family:system-ui,"Segoe UI","Noto Sans TC","Microsoft JhengHei",sans-serif;font-size:15px}
main{max-width:1120px;margin:0 auto;padding:24px 16px 56px}a{color:var(--accent);text-underline-offset:2px}
h1{font-size:24px;margin:0;line-height:1.3}h2{font-size:17px;margin:0 0 12px}h3{font-size:14px;margin:16px 0 6px;color:var(--muted);font-weight:600}
p{margin:0}code{font-family:ui-monospace,Consolas,monospace;font-size:.92em;background:var(--raised);padding:1px 5px;border-radius:4px}
.muted{color:var(--muted)}.small{font-size:13px}.num{font-variant-numeric:tabular-nums}
header{display:flex;flex-wrap:wrap;gap:8px 24px;align-items:flex-start;justify-content:space-between;margin-bottom:16px}
header .goal{max-width:70ch;margin-top:4px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:16px 18px;margin-bottom:16px}
.attention{background:var(--attention);border-color:var(--warning)}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 16px}@media (max-width:820px){.grid{grid-template-columns:minmax(0,1fr)}}
.tiles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:16px}@media (max-width:640px){.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px 14px}.tile b{display:block;font-size:22px;line-height:1.3}
.status{display:inline-flex;align-items:center;gap:6px;white-space:nowrap;font-size:13px}
.status i{font-style:normal;display:inline-flex;width:18px;height:18px;border-radius:50%;align-items:center;justify-content:center;font-size:11px;border:1.5px solid currentColor}
.good{color:var(--good)}.accent{color:var(--accent)}.warning{color:var(--warning)}.serious{color:var(--serious)}.critical{color:var(--critical)}.idle{color:var(--idle)}
.status span{color:var(--ink)}.status.unknown i{border-style:dashed}
.chip{display:inline-block;border:1px solid var(--line);border-radius:6px;padding:0 7px;font-size:12px;color:var(--muted);background:var(--raised)}
ul.plain{list-style:none;margin:0;padding:0}ul.plain>li{padding:8px 0;border-top:1px solid var(--line)}ul.plain>li:first-child{border-top:0;padding-top:0}
.row{display:grid;grid-template-columns:22px minmax(0,1fr) auto;gap:4px 10px;align-items:start}
.meter{height:8px;border-radius:4px;background:var(--track);overflow:hidden}.meter>span{display:block;height:100%;border-radius:4px;background:var(--accent)}
.progress{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:10px;align-items:center;margin-top:6px}
.part{padding:12px 0;border-top:1px solid var(--line)}.part:first-of-type{border-top:0;padding-top:0}.part.current{border-left:3px solid var(--accent);margin-left:-18px;padding-left:15px}
.part h4{margin:0;font-size:15px;font-weight:600;overflow-wrap:anywhere}.goal1{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
details>summary{cursor:pointer;color:var(--muted);font-size:13px}details>summary:hover{color:var(--ink)}.part details{margin-top:8px}
ul.slices{margin-top:6px}ul.slices>li{display:grid;grid-template-columns:18px 72px minmax(0,1fr) auto;gap:0 8px;padding:3px 0;border:0;font-size:14px}
.slices span{overflow-wrap:anywhere}.folded{padding-bottom:12px;border-bottom:1px solid var(--line);margin-bottom:12px}.folded>.part:first-of-type{padding-top:12px}
.day{display:grid;grid-template-columns:84px minmax(0,1fr);gap:4px 14px;padding:8px 0;border-top:1px solid var(--line)}.day:first-of-type{border-top:0}
.event{display:grid;grid-template-columns:22px minmax(0,1fr);gap:0 8px;padding:2px 0}.event>span{overflow-wrap:anywhere}.grid .event .label{display:block}.day>.small{white-space:nowrap}details>ul.plain{margin-top:8px}
.checks{margin:6px 0 0;padding-left:0;list-style:none}.checks li{font-size:14px}.checks .off{color:var(--muted)}
footer{color:var(--muted);font-size:13px;margin-top:24px}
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
        title = f' title="{esc(raw)}"' if raw and clean_differs(raw, keyword) else ""
        return f'<span class="status {css}"{title}><i aria-hidden="true">{icon}</i><span>{esc(label)}</span></span>'
    text = raw or "未標示"
    cut = text if len(text) <= STATUS_LENGTH else text[:STATUS_LENGTH] + "…"
    return f'<span class="status idle unknown" title="{esc(text)}"><i aria-hidden="true">?</i><span>{esc(cut)}</span></span>'


def clean_differs(raw: str, keyword: str) -> bool:
    return raw.strip().lower() != keyword


def meter(done: int, total: int, label: str) -> str:
    if not total:
        return ""
    percent = round(100 * done / total)
    return (f'<div class="progress"><div class="meter" role="meter" aria-label="{esc(label)}" aria-valuemin="0" '
            f'aria-valuemax="{total}" aria-valuenow="{done}"><span style="width:{percent}%"></span></div>'
            f'<span class="small num muted">{done}/{total}</span></div>')


class Page:
    def __init__(self, state: dict, out: Path, generated: datetime.datetime):
        self.state = state
        self.out = out
        self.root = Path(state["root"])
        self.generated = generated

    def link(self, rel_path: str, label: str) -> str:
        """A link to a project file; `label` is HTML that is already escaped."""
        if not rel_path:
            return ""
        target = self.root / rel_path
        try:
            href = quote(os.path.relpath(target, self.out).replace(os.sep, "/"))
        except ValueError:  # another drive on Windows
            href = target.as_uri()
        return f'<a href="{esc(href)}">{label}</a>'

    def document(self, title: str, body: str) -> str:
        stamp = self.generated.strftime("%Y-%m-%d %H:%M")
        return (
            '<!doctype html>\n<html lang="zh-Hant"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{esc(title)}</title><style>{CSS}</style></head><body><main>{body}"
            f"<footer>由 beacon_view.py 於 {esc(stamp)} 從 <code>.beacon/</code> 的 Markdown 產生；"
            "內容以 Markdown 為準，請勿手改這個檔案。</footer></main></body></html>\n"
        )

    # --- index ---------------------------------------------------------------

    def index(self) -> str:
        state, current, stats = self.state, self.state["current"], self.state["stats"]
        status = status_badge(current["status"], current["statusRaw"]) if current else status_badge(None, "沒有 CURRENT.md")
        head = (
            f'<header><div><h1>{esc(state["name"])} <span class="chip">format {state["format"]}</span></h1>'
            f'<p class="goal muted">{inline(state["goal"])}</p></div>'
            f'<div class="small">{status}<br><span class="muted">產生於 {self.generated.strftime("%m/%d %H:%M")}</span></div></header>'
        )
        waiting = self.waiting_items()
        tiles = [
            ("PART 完成", f'{stats["partsDone"]}/{stats["parts"]}'), ("SLICE 完成", f'{stats["slicesDone"]}/{stats["slices"]}'),
            ("未結事故", str(stats["openIncidents"])),
            ("BACKLOG 待分類／觀察中", str(sum(i["status"] in ("triage", "observing") for i in state["backlog"]))),
        ]
        tiles_html = '<section class="tiles">' + "".join(
            f'<div class="tile"><b class="num">{esc(value)}</b><span class="small muted">{esc(label)}</span></div>' for label, value in tiles
        ) + "</section>"
        body = (
            head + self.waiting_card(waiting) + tiles_html
            + f'<div class="grid"><div>{self.current_card()}{self.incidents_card()}{self.timeline_card()}</div>'
            + f'<div>{self.parts_card()}{self.backlog_card()}</div></div>' + self.warnings_card()
        )
        return self.document(f'{state["name"]} · Beacon 進度', body)

    def waiting_items(self) -> list:
        items, current = [], self.state["current"]
        if current:
            for entry in current["waiting"]:
                items.append((TAGS.get(entry["tag"], entry["tag"]), inline(entry["text"])))
        for incident in self.state["incidents"]:
            if incident["status"] not in ("resolved", "abandoned") and incident["approval"]:
                items.append(("核准", f'事故「{inline(incident["title"])}」：{inline(incident["approval"])} {self.link(incident["path"], "開啟紀錄")}'))
        return items

    def waiting_card(self, items: list) -> str:
        current = self.state["current"]
        notes = ""
        if current and current["status"] in ("blocked", "recovering"):
            stated = re.sub(r"^\W*[A-Za-z-]+[\s—–:：,，;；-]*", "", current["statusRaw"])  # the words after "blocked"
            stated = re.sub(r"^[（(](.*)[）)]$", r"\1", stated)
            reasons = [inline(b) for b in current["blockers"]] or ([esc(stated)] if stated else [])
            notes = f'<div style="margin-top:8px">{status_badge(current["status"])}<ul class="checks">{"".join(f"<li>{r}</li>" for r in reasons)}</ul></div>'
        if not items and not notes:
            if current and not current["hasWaiting"]:
                return ('<section class="card"><h2>等你處理</h2><p class="muted">CURRENT 沒有「Waiting On User」區塊，'
                        "所以這裡看不出有沒有事情在等你。</p></section>")
            return ('<section class="card"><h2>等你處理</h2><p class="muted"><span class="status good"><i aria-hidden="true">✓</i>'
                    "<span>目前沒有等你處理的事</span></span></p></section>")
        rows = "".join(
            f'<li class="row"><span class="status warning"><i aria-hidden="true">!</i></span><div>{text}</div><span class="chip">{esc(tag or "待處理")}</span></li>'
            for tag, text in items
        )
        listing = f'<ul class="plain">{rows}</ul>' if rows else ""
        heading = f'等你處理 <span class="num">（{len(items)}）</span>' if items else "目前停在這裡"
        return f'<section class="card attention"><h2>{heading}</h2>{listing}{notes}</section>'

    def incidents_card(self) -> str:
        rows = [
            f'<li class="row" style="grid-template-columns:minmax(0,1fr) auto"><div>{self.link(i["path"], inline(i["title"]))}<div class="small muted">'
            f'{esc(" · ".join(x for x in ("-".join(y for y in (i["part"], i["slice"]) if y), i["opened"] and "開啟 " + i["opened"]) if x))}</div></div>'
            f'{status_badge(i["status"], i["statusRaw"])}</li>'
            for i in self.state["incidents"] if i["status"] not in ("resolved", "abandoned")
        ]
        return f'<section class="card"><h2>未結事故</h2><ul class="plain">{"".join(rows)}</ul></section>' if rows else ""

    def current_card(self) -> str:
        state, current = self.state, self.state["current"]
        if not current or not (current["part"] and (current["slice"] or current["sliceText"])) or current["status"] == "planning-only":
            designing = next((p for p in state["parts"] if p["status"] in ("designing", "active")), None)
            note = f'下一步：{esc(designing["name"])}' if designing else "目前沒有進行中的 SLICE。"
            badge = status_badge(current["status"] if current else None, current["statusRaw"] if current else "")
            return f'<section class="card"><h2>目前進行</h2>{badge}<p class="muted" style="margin-top:8px">{note}</p></section>'
        part = next((p for p in state["parts"] if p["key"] == current["part"]), None)
        item = next((s for s in (part["slices"] if part else []) if s["id"] == current["slice"]), None)
        title = item["title"] if item and item["title"] else current["sliceText"] if current["sliceText"].lower() != current["slice"] else ""
        goal = current["goal"] or (item["goal"] if item else "")
        blocks = [
            f'<h2>目前進行</h2><p class="small muted">{esc(" · ".join(x for x in (part["name"] if part else current["part"], current["slice"]) if x))}</p>',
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
        manual = [m["item"] for m in (state["result"] or {}).get("manualQa", []) if isinstance(m, dict) and m.get("item")] or ([current["manualQa"]] if current["manualQa"] else [])
        if manual:
            blocks.append("<h3>手動驗收</h3><ul class=\"checks\">" + "".join(f"<li>☐ {inline(m)}</li>" for m in manual) + "</ul>")
        links = [self.link(part["design"], "設計") if part else "", self.link(part["todo"], "SLICE 清單") if part else "",
                 self.link(".beacon/CURRENT.md", "CURRENT.md")]
        blocks.append('<p class="small" style="margin-top:14px">' + " · ".join(l for l in links if l) + "</p>")
        return f'<section class="card">{"".join(blocks)}</section>'

    def result_line(self) -> str:
        result = self.state["result"]
        if not result:
            return '<p class="small muted">這個 SLICE 還沒有驗證紀錄</p>'
        commands = result.get("commands") or []
        failed = [c for c in commands if isinstance(c, dict) and c.get("status") != "passed"]
        when = str(result.get("ranAt", ""))[:16].replace("T", " ")
        detail = f'{len(commands)} 個指令' + (f'，{len(failed)} 個沒過：' + "、".join(f"<code>{esc(c.get('run', ''))[:80]}</code>" for c in failed) if failed else "")
        return f'<p class="small">{status_badge(result.get("status"))} <span class="muted">{esc(when)} · {detail}</span></p>'

    def parts_card(self) -> str:
        current_part = (self.state["current"] or {}).get("part")
        rows, finished = [], []
        fold = sum(p["status"] == "done" and p["key"] != current_part for p in self.state["parts"]) > DONE_PARTS
        for part in self.state["parts"]:
            slices = part["slices"]
            done = sum(s["status"] == "done" for s in slices)
            active = part["key"] == current_part
            listing = ""
            if slices:
                lines = "".join(
                    f'<li><span aria-hidden="true" class="{STATUS.get(s["status"], ("?", "", "idle"))[2]}">{STATUS.get(s["status"], ("?", "", "idle"))[0]}</span>'
                    f'<span class="num small muted">{esc(s["id"])}</span><span>{inline(s["title"])}</span>'
                    f'<span class="small muted">{esc(STATUS[s["status"]][1]) if s["status"] in STATUS else esc((s["statusRaw"] or "未標示")[:24])}'
                    f'{" · " + esc(s["date"][5:].replace("-", "/")) if s["date"] else ""}</span></li>'
                    for s in slices
                )
                listing = f'<details{" open" if active else ""}><summary>{len(slices)} 個 SLICE</summary><ul class="plain slices">{lines}</ul></details>'
            (finished if fold and part["status"] == "done" and not active else rows).append(
                f'<div class="part{" current" if active else ""}"><div class="row" style="grid-template-columns:minmax(0,1fr) auto"><h4>{esc(part["name"])}</h4>'
                f'{status_badge(part["status"], part["statusRaw"])}</div>'
                f'<p class="small muted goal1" title="{plain(part["goal"])}">{inline(part["goal"])}</p>{meter(done, len(slices), part["name"])}{listing}</div>'
            )
        if finished:
            rows.insert(0, f'<details class="folded"><summary>已完成的 PART（{len(finished)}）</summary>{"".join(finished)}</details>')
        return f'<section class="card"><h2>PART 進度</h2>{"".join(rows) or "<p class=muted>PLAN 裡還沒有 PART。</p>"}</section>'

    # --- timeline --------------------------------------------------------------

    def event_row(self, event: dict) -> str:
        icon, label, css = KINDS[event["kind"]]
        where = "-".join(x for x in (event["part"], event["slice"]) if x) if event["kind"] != "part-done" else ""
        title = self.link(event["path"], inline(event["title"])) if event["path"] else inline(event["title"])
        guess = "" if event["source"] in STATED or not event["date"] else ' <span class="chip">日期推定</span>'
        return (f'<div class="event"><span class="{css}" aria-hidden="true">{icon}</span><span><span class="small muted label">{esc(label)}'
                f'{" · " + esc(where) if where else ""}</span> {title}{guess}</span></div>')

    def days(self, events: list) -> str:
        groups: list = []
        for event in events:
            if not groups or groups[-1][0] != event["date"]:
                groups.append((event["date"], []))
            groups[-1][1].append(event)
        html_parts = []
        for date, group in groups:
            try:
                day = datetime.date.fromisoformat(date) if date else None
                label = f'<time datetime="{date}" class="num">{day.month}/{day.day}（{WEEKDAYS[day.weekday()]}）</time>' if day else "日期不明"
            except ValueError:  # looks like a date, but is not one
                label = esc(date)
            html_parts.append(f'<div class="day"><div class="small muted">{label}</div><div>{"".join(self.event_row(e) for e in group)}</div></div>')
        return "".join(html_parts)

    def timeline_card(self) -> str:
        events = self.state["timeline"]
        if not events:
            return '<section class="card"><h2>開發軌跡</h2><p class="muted">還沒有完成的 SLICE、事故或 BACKLOG 紀錄。</p></section>'
        more = f'<p class="small" style="margin-top:12px"><a href="history.html">完整軌跡（{len(events)} 筆）→</a></p>'
        return f'<section class="card"><h2>開發軌跡</h2>{self.days(events[:RECENT_EVENTS])}{more}</section>'

    def history(self) -> str:
        sections, month = [], object()
        for event in self.state["timeline"]:
            key = event["date"][:7] if event["date"] else None
            if key != month:
                month = key
                sections.append((key, []))
            sections[-1][1].append(event)
        body = [f'<header><div><h1>{esc(self.state["name"])} · 完整軌跡</h1><p class="small"><a href="index.html">← 回進度頁</a></p></div></header>']
        for key, events in sections:
            title = f"{int(key[:4])} 年 {int(key[5:])} 月" if key else "日期不明"
            body.append(f'<section class="card"><h2>{title} <span class="small muted num">（{len(events)} 筆）</span></h2>{self.days(events)}</section>')
        if not sections:
            body.append('<section class="card"><p class="muted">還沒有任何紀錄。</p></section>')
        return self.document(f'{self.state["name"]} · 完整軌跡', "".join(body))

    # --- backlog and warnings --------------------------------------------------

    def backlog_card(self) -> str:
        backlog = self.state["backlog"]
        if not backlog:
            return '<section class="card"><h2>BACKLOG</h2><p class="muted">沒有 BACKLOG 條目。</p></section>'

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
                out.append(f'<li><div><code>{esc(item["id"] or "—")}</code> <strong>{inline(item["title"])}</strong></div>'
                           f'<div class="small muted">{" · ".join(meta)}</div>'
                           f'{"<div class=small>" + inline(shorten(item["summary"])) + "</div>" if item["summary"] else ""}</li>')
            return f'<ul class="plain">{"".join(out)}</ul>'

        blocks = []
        for status in (*BACKLOG_OPEN, None, "done", "dropped"):
            items = [i for i in backlog if i["status"] == status]
            if not items:
                continue
            label = STATUS[status][1] if status else "狀態未標示"
            opened = status in ("triage", "observing") and len(items) <= OPEN_ITEMS
            blocks.append(f'<details{" open" if opened else ""} style="margin-top:8px"><summary>{esc(label)}（{len(items)}）</summary>{rows(items)}</details>')
        return f'<section class="card"><h2>BACKLOG</h2>{"".join(blocks)}<p class="small" style="margin-top:10px">{self.link(".beacon/BACKLOG.md", "BACKLOG.md")}</p></section>'

    def warnings_card(self) -> str:
        warnings = self.state["warnings"]
        if not warnings:
            return ""
        lines = "".join(f"<li>{self.warning_text(w)}</li>" for w in warnings[:200])
        rest = f'<li class="muted">……還有 {len(warnings) - 200} 條</li>' if len(warnings) > 200 else ""
        return (f'<section class="card"><h2>格式提醒 <span class="small muted num">（{len(warnings)}）</span></h2>'
                '<p class="small muted">這些地方跟 Beacon 範本不一致，不影響使用；整理後頁面會更準確。</p>'
                f"<details><summary>展開</summary><ul class=\"plain small\">{lines}{rest}</ul></details></section>")

    def warning_text(self, w: dict) -> str:
        file = self.link(w["file"], esc(w["file"].replace(".beacon/", "", 1)))
        code = w["code"]
        if code == "unknown-status":
            return f'{file}：{esc(w["where"])} 的狀態「{esc(w["raw"][:80])}」不在標準用詞裡'
        if code == "current-mismatch":
            return f'{file}：還停在 {esc(w["where"])}，清單上它是「{esc(w["raw"][:80])}」'
        if code == "archived-not-done":
            return f'{file}：{esc(w["where"])} 已經封存到 done/，清單卻還寫「{esc(w["raw"][:80])}」'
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
    parser = argparse.ArgumentParser(description="Render .beacon/ as a read-only progress page.")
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
    write(out / "history.html", page.history())
    write(out / "index.html", page.index())
    stats = state["stats"]
    print(f"wrote {out / 'index.html'}")
    print(f"PART {stats['partsDone']}/{stats['parts']}, SLICE {stats['slicesDone']}/{stats['slices']}, "
          f"waiting on user {len(page.waiting_items())}, format warnings {len(state['warnings'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
