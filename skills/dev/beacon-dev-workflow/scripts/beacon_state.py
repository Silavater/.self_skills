"""Read a project's .beacon/ Markdown into one plain dictionary. Nothing is written.

Python 3.8+, standard library only. beacon_view.py renders the result; warnings carry
codes, so other tools (such as a future state checker) can reuse them.

  from beacon_state import load_state
  state = load_state(Path("."))

The Markdown is the authority. Real projects drift from the templates, so parsing is
lenient: an unknown status keeps its original text and adds a warning instead of failing.
Titles, goals and summaries keep their Markdown marks; names and status texts are plain.
"""
from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from itertools import islice, takewhile
from pathlib import Path

KEYWORDS = {
    "part": ("planned", "designing", "active", "blocked", "deferred", "done"),
    "slice": ("planned", "ready", "active", "recovering", "blocked", "deferred", "done", "abandoned"),
    "current": ("planning-only", "active", "recovering", "blocked"),
    "incident": ("open", "recovering", "resolved", "blocked", "abandoned"),
    "backlog": ("triage", "observing", "promoted", "deferred", "done", "dropped"),
}
ALL_KEYWORDS = {word for words in KEYWORDS.values() for word in words}
SYNONYMS = {
    "complete": "done", "completed": "done", "closed": "done", "finished": "done", "archived": "done",
    "in-progress": "active", "ongoing": "active", "doing": "active", "started": "active", "design": "designing",
    "paused": "deferred", "postponed": "deferred", "on-hold": "deferred", "parked": "deferred", "shelved": "deferred",
    "idle": "planning-only", "inactive": "planning-only",
    "todo": "planned", "queued": "planned", "pending": "planned", "proposed": "planned", "placeholder": "planned",
    "fixed": "resolved", "solved": "resolved", "recorded": "open",
    "watch": "observing", "watching": "observing", "monitoring": "observing", "in-discussion": "triage",
    "promoted-to-plan": "promoted", "cancelled": "dropped", "canceled": "dropped", "wontfix": "dropped",
    "superseded": "abandoned",
}
CHINESE = (
    ("擱置", "deferred"), ("暫停", "deferred"), ("延後", "deferred"), ("暫緩", "deferred"),
    ("觀察", "observing"), ("進行中", "active"), ("已完成", "done"), ("完成", "done"), ("結案", "done"),
    ("已處理", "done"), ("已解決", "done"),
    ("卡住", "blocked"), ("待分類", "triage"), ("待提案", "triage"), ("候選", "triage"), ("登記", "triage"), ("排入", "promoted"),
    ("規劃", "planned"), ("計畫", "planned"), ("放棄", "abandoned"),
)
NEGATIONS = ("未", "不", "沒", "沒有", "尚未")
# A keyword that is valid for one artifact, read in the place of another.
ADAPT = {
    ("incident", "done"): "resolved", ("incident", "active"): "open", ("incident", "triage"): "open",
    ("incident", "observing"): "open",
    ("current", "done"): "planning-only", ("current", "planned"): "planning-only", ("current", "designing"): "planning-only",
    ("part", "triage"): "planned", ("slice", "triage"): "planned",
    ("part", "planning-only"): "designing", ("part", "ready"): "planned", ("part", "recovering"): "active",
    ("slice", "planning-only"): "planned", ("slice", "designing"): "planned", ("slice", "dropped"): "abandoned",
    ("backlog", "open"): "triage", ("backlog", "planned"): "promoted", ("backlog", "active"): "promoted",
    ("backlog", "abandoned"): "dropped", ("backlog", "resolved"): "done",
}
STOPPED = ("deferred", "abandoned", "blocked")  # archived without being finished
OPEN = ("planned", "ready", "active", "recovering")
LIVE = ("active", "recovering", "blocked")

PART = r"part-\d+(?:\.\d+)?[A-Za-z]?"
SLICE = r"slice-[A-Za-z0-9]+(?:-[A-Za-z0-9]+|\.\d+)*"  # slice-001, slice-B, slice-007-recovery, slice-005-alt.1
STATUS_WORDS = "|".join(sorted(map(re.escape, ALL_KEYWORDS | set(SYNONYMS) | {"in progress"}), key=len, reverse=True))

DATE = re.compile(r"(?<!\d)(20\d\d-\d\d-\d\d)(?!\d)")
PART_KEY = re.compile(PART + r"(?![A-Za-z0-9])", re.I)
SLICE_ID = re.compile(SLICE, re.I)
SLICE_START = re.compile(rf"^[*`~\s]*(?:({PART})-)?({SLICE})[*`~]*(.*)$", re.I)
STATUS_FIELD = re.compile(  # Status: x, **Status**: x, > **狀態：x**, 狀態（2026-07-10）：x
    r"^\s*(?:>\s*)*(?:[-*]\s+)?(?:\*\*)?(?:status|state|狀態)(?:\s*[（(][^）)\n]{0,30}[）)])?(?:\*\*)?\s*[:：]\s*(.*?)\s*$", re.I
)
# "Title — DONE" and "Title — [x] done 2026-01-05 (commit)"; "Title — done right" is only a title.
TITLE_STATUS = re.compile(
    rf"^(.*)(?:\s*[—–]+\s*|\s+-+\s+)"
    rf"(?:\[([ xX])\]\s*(.*)|((?:\*\*)?(?:{STATUS_WORDS})(?:\*\*)?(?:\s*$|\s*[（(，,;；:：—–].*|\s+20\d\d-.*)))$", re.I,
)
CHECKED_LINE = re.compile(r"^\s*(?:>\s*)*✅\s*(.*)$")
LABELED_DATE = re.compile(  # Completed: 2026-01-05, 歸檔日：2026-01-05, Archived on 2026-01-05
    r"^\s*(?:>\s*)*(?:[-*]\s+)?(?:\*\*)?(?:completed|closed|finished|archived|done|date|完成|結案|封存|歸檔|日期)"
    r"(?:[^:：\n]{0,20}[:：][^\n]*?|\s+(?:on\s+)?)(20\d\d-\d\d-\d\d)", re.I | re.M,
)
NOT_FINISH_DATE = re.compile(r"promot|open|start|creat|begin|raised|designed|ruled|升格|開工|開始|認領|提出|建立|裁定", re.I)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
CHECKBOX = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s*(.*)$")
TOP_BULLET = re.compile(r"^[-*]\s+")
LIST_MARK = re.compile(r"^(?:[-*]|\d+[.)])\s+(?:\[[ xX]\]\s+)?")
NEXT_FIELD = re.compile(r"^\s*(?:(?:[-*]|\d+[.)])\s|#|\||```|[A-Za-z][\w /]{0,24}[:：]|[一-鿿]{1,8}[:：])")
BACKLOG_ID = re.compile(r"^[*`~\s]*([A-Za-z]{1,12}-?\d+[A-Za-z]?)[*`~]*(?:\s*[:：.)、—–-]+\s*|\s+|$)(.*)$")
BACKLOG_FIELD = re.compile(
    r"^\s*(?:>\s*)*(?:[-*]\s+)?(?:\*\*)?(?:type|status|state|raised|seen|source|related|priority|escalate when|"
    r"類型|狀態|來源|提出|升級條件)[^:：\n]{0,30}[:：]", re.I
)
EMPTY = re.compile(
    r"^(?:$|無\s|[（(]?(?:none(?: active)?|n/a|nothing|no (?:known |active |current )?blockers?|目前沒有|沒有|無|-|—)"
    r"\s*(?:$|[.。,，;；(（）)—–-]))", re.I
)
ATTACHMENT = ("verification", "evidence", "report", "design", "record", "incident")  # done/ files that are not snapshots
SNAPSHOT_TAIL = re.compile(r"(?:-(?:done|current|snapshot|final|full|closed|closeout|archived|shelved|todo))+$", re.I)
CJK = "　-〿一-鿿＀-￯"
CURRENT_MAX_LINES = 250
BACKLOG_MAX_LINES = 500


class BeaconNotFound(Exception):
    """The project has no .beacon/ folder."""


# --- text helpers -----------------------------------------------------------

def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")


def read_head(path: Path, lines: int = 40) -> str:
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        return "".join(islice(handle, lines)).replace("\r\n", "\n")


def clean(text: str) -> str:
    """Plain words without Markdown marks: for comparing, names and status texts."""
    return re.sub(r"\*\*|~~|`", "", text or "").strip()


def shown(text: str) -> str:
    """Text for display: keeps Markdown marks, except one that lost its partner."""
    text = (text or "").strip()
    for mark in ("**", "~~", "`"):
        if text.count(mark) % 2:
            at = text.rfind(mark)
            text = text[:at] + text[at + len(mark):]
    return text.strip()


def is_empty(text: str) -> bool:
    return bool(EMPTY.match(clean(text)))


def marked_lines(text: str):
    """(line, inside a ``` block) pairs, so headings and fields inside code samples can be ignored."""
    fenced = False
    for line in text.split("\n"):
        fence = line.lstrip().startswith("```") and "```" not in line.lstrip()[3:]
        yield line, fenced or fence
        fenced ^= fence


def unfenced_lines(text: str):
    return (line for line, fenced in marked_lines(text) if not fenced)


def sections(text: str) -> dict:
    """{lowercase level-2 heading: body} for a Markdown file."""
    result: dict = {}
    title = ""
    for line, fenced in marked_lines(text):
        match = None if fenced else HEADING.match(line)
        if match and len(match.group(1)) == 2:
            title = clean(match.group(2)).lower()
            result.setdefault(title, [])
        elif title:
            result[title].append(line)
    return {key: "\n".join(body).strip("\n") for key, body in result.items()}


def find_section(parts: dict, *starts: str) -> str:
    return next((body for key, body in parts.items() if key.startswith(starts)), "")


def join_lines(lines) -> str:
    """One line of text: list items are separated, and wrapped Chinese gets no extra space."""
    text = ""
    for line in lines:
        line = re.sub(r"^(?:>\s*)+", "", line.strip())
        piece = LIST_MARK.sub("", line)
        if not text:
            text = piece
        elif piece != line and not text.endswith((":", "：")):
            text = text.rstrip("；;、,， ") + " · " + piece
        elif re.search(f"[{CJK}]$", text) and re.match(f"[{CJK}]", piece):
            text += piece
        else:
            text += " " + piece
    return text


def first_paragraph(text: str) -> str:
    """The first paragraph, with the list it introduces; "" when a heading, a table or code comes first."""
    lines: list = []
    for line in text.split("\n"):
        introduces = not lines or lines[-1].rstrip(" *").endswith((":", "："))
        if HEADING.match(line) or line.lstrip().startswith(("|", "```")) or not (line.strip() or introduces):
            break
        if line.strip():
            lines.append(line)
    return join_lines(lines)


def list_items(text: str, start=TOP_BULLET) -> list:
    """Lines of each list item with its wrapped lines; a separate paragraph counts as an item."""
    items: list = []
    gap = True
    for line in unfenced_lines(text):
        if not line.strip():
            gap = True
            continue
        if start.match(line) or TOP_BULLET.match(line) or not items or (gap and not line.startswith((" ", "\t"))):
            items.append([])
        items[-1].append(line)
        gap = False
    return items


def bullets(text: str) -> list:
    return [item for item in (shown(join_lines(lines)) for lines in list_items(text)) if not is_empty(item)]


def split_row(line: str) -> list:
    """Cells of a Markdown table row; | inside backticks or escaped as \\| stays in the cell."""
    cells, cell, code = [], "", False
    text = line.strip()
    text = text[1:] if text.startswith("|") else text
    i = 0
    while i < len(text):
        char = text[i]
        if char == "\\" and i + 1 < len(text) and text[i + 1] == "|":
            cell += "|"
            i += 2
            continue
        if char == "`":
            code = not code
        if char == "|" and not code:
            cells.append(cell.strip())
            cell = ""
        else:
            cell += char
        i += 1
    if cell.strip():
        cells.append(cell.strip())
    return cells


def tables(text: str):
    """Yield each table as a list of rows (lists of cells), separator rows removed."""
    rows: list = []
    for line in list(unfenced_lines(text)) + [""]:
        if line.lstrip().startswith("|"):
            cells = split_row(line)
            if not re.fullmatch(r"[\s:|-]*", "".join(cells)):
                rows.append(cells)
        elif rows:
            yield rows
            rows = []


def column(header: list, names: tuple, default: int) -> int:
    return next((i for i, cell in enumerate(header) if clean(cell).lower().startswith(names)), default)


# --- fields and status ------------------------------------------------------

def simple_field(name: str):
    return re.compile(rf"^\s*(?:[-*]\s+)?(?:\*\*)?(?:{name})(?:\*\*)?\s*[:：]\s*(.*?)\s*$", re.I)


def field(lines, pattern) -> str | None:
    return next((match.group(1) for match in map(pattern.match, lines) if match), None)


def labelled(lines: list, names: str) -> str:
    """Text of `Name: ...`, on the same line or below it, or under a `### Name` heading."""
    pattern, heading = simple_field(names), re.compile(rf"^#+\s+(?:{names})\s*$", re.I)
    for i, line in enumerate(lines):
        match = pattern.match(line)
        if match and match.group(1):
            return join_lines([match.group(1), *takewhile(lambda l: l.strip() and not NEXT_FIELD.match(l), lines[i + 1:])])
        if match or heading.match(line):
            return first_paragraph("\n".join(lines[i + 1:]))
    return ""


def status_field(lines) -> str | None:
    """Text after Status:. A date that sits in the label, as in 狀態（2026-07-10）：, is moved into it."""
    for match in map(STATUS_FIELD.match, unfenced_lines("\n".join(lines))):
        if match:
            raw, label = match.group(1), DATE.search(match.string[:match.start(1)])
            return f"{raw}（{label.group(1)}）" if label and not DATE.search(raw) else raw
    return None


def title_status(title: str) -> tuple:
    """(title, status text) for headings that end with their status, else (title, "")."""
    match = TITLE_STATUS.match(title)
    if match:
        box, boxed, plain = match.group(2), match.group(3), match.group(4)
        return match.group(1), plain or boxed or ("planned" if box == " " else "done")
    return (title.replace("✅", ""), "done") if "✅" in title else (title, "")


def normalize_status(raw: str, kind: str):
    """(canonical keyword or None, date in the text or None) for a raw status text."""
    date = DATE.search(raw or "")
    date = date.group(1) if date else None
    text = clean(re.sub(r"~~.*?~~", "", raw or ""))
    text = re.sub(r"^[\W_]+", "", re.sub(r"^\[[ xX]\]", "", text))
    if not text:
        return None, date
    lowered = text.lower()
    token = re.split(r"[\s,，;；:：。（(—–/|]", text, maxsplit=1)[0].strip("-_").lower()
    if re.match(r"in[\s-]progress\b", lowered):
        token = "in-progress"
    elif re.match(r"planning[\s-]only\b", lowered):
        token = "planning-only"
    keyword = None
    for candidate in (token, token.split("-")[0]):
        if candidate in ALL_KEYWORDS or candidate in SYNONYMS:
            keyword = SYNONYMS.get(candidate, candidate)
            break
    if keyword is None:
        segment = re.split(r"[，,。；;（(]", text, maxsplit=1)[0]
        for word, mapped in CHINESE:
            index = segment.find(word)
            if index >= 0 and not segment[:index].endswith(NEGATIONS):
                keyword = mapped
                break
    if keyword is not None and keyword not in KEYWORDS[kind]:
        keyword = ADAPT.get((kind, keyword))
    return keyword, date


# --- artifacts --------------------------------------------------------------

def parse_plan(text: str) -> dict:
    goal = find_section(sections(text), "project goal", "goal")
    plan = {"format": 2 if re.search(r"^\s*Beacon format:\s*2\b", text, re.I | re.M) else 1,
            "goal": shown(first_paragraph(re.sub(r"^(?:\s*#+ .*\n)+", "", goal))), "parts": []}
    seen = set()
    all_tables = list(tables(text))
    for rows in [t for t in all_tables if column(t[0], ("status", "狀態"), -1) >= 0] or all_tables:
        status_at, goal_at = column(rows[0], ("status", "狀態"), 1), column(rows[0], ("goal", "目標"), 2)
        for cells in rows:
            match = PART_KEY.match(clean(cells[0])) if cells else None
            if not match or match.group(0).lower() in seen:
                continue
            seen.add(match.group(0).lower())
            raw = cells[status_at] if len(cells) > status_at else ""
            keyword, date = normalize_status(raw, "part")
            plan["parts"].append({
                "key": match.group(0).lower(), "name": clean(cells[0]), "status": keyword, "statusRaw": clean(raw),
                "date": date, "goal": shown(cells[goal_at]) if len(cells) > goal_at else "",
            })
    return plan


def parse_slices(text: str, part_key: str) -> list:
    """Slices from TODO headings, or from a closed PART's compact index table."""
    def entry(part, slice_id, title, raw, lines, goal=""):
        keyword, date = normalize_status(raw, "slice")
        return {"part": (part or part_key).lower(), "id": slice_id.lower(), "title": shown(re.sub(r"^[\s:：—–-]+", "", title)),
                "status": keyword, "statusRaw": clean(raw), "date": date, "goal": shown(goal), "lines": lines}

    blocks: list = []
    block = None
    for number, (line, fenced) in enumerate(marked_lines(text)):
        heading = None if fenced else HEADING.match(line)
        level = len(heading.group(1)) if heading else 0
        match = SLICE_START.match(heading.group(2)) if level > 1 else None
        if match and not (block and level > block["level"] and match.group(2).lower() == block["id"]):
            block = {"level": level, "part": match.group(1), "id": match.group(2).lower(), "title": match.group(3), "lines": [],
                     "start": number}
            blocks.append(block)
        elif heading and block and level <= block["level"]:
            block = None
        elif block:
            block["lines"].append(line)
    slices = []
    for block in blocks:
        title, raw = block["title"], status_field(block["lines"])
        if raw is None:
            title, raw = title_status(title)
        span = [block["start"], block["start"] + 1 + len(block["lines"])]  # [heading, end) in the file
        slices.append(entry(block["part"], block["id"], title, raw, span, labelled(block["lines"], "goal|目標")))
    if slices:
        return slices
    numbered = list(enumerate(text.split("\n")))
    for rows in tables(text):
        status_at = column(rows[0], ("status", "狀態"), 1)
        for cells in rows:
            match = SLICE_START.match(cells[0]) if cells else None
            if match and len(cells) > status_at:
                row = next((i for i, l in numbered if l.lstrip().startswith("|") and split_row(l)[:1] == cells[:1]), None)
                span = [row, row + 1] if row is not None else None
                slices.append(entry(match.group(1), match.group(2), match.group(3), cells[status_at], span))
    return slices


ANSWER = re.compile(r"\s+(?:→|->)\s+")


def waiting_section(text: str) -> tuple:
    """(open items, answered items) of a Waiting On User section.

    Open: `- [decision] question`. Answered: `- [x] [decision] question → answer (YYYY-MM-DD)`."""
    waiting, answered = [], []
    for lines in list_items(text):
        box = CHECKBOX.match(lines[0])
        item = shown(join_lines(lines))
        if is_empty(item):
            continue
        match = re.match(r"^\[([\w-]+)\]\s*(.*)$", item, re.S)
        tag, body = (match.group(1).lower(), match.group(2)) if match else ("", item)
        if box and box.group(1) in "xX":
            pieces = ANSWER.split(body, maxsplit=1)
            answer = pieces[1] if len(pieces) > 1 else ""
            date = DATE.search(answer) or DATE.search(body)
            answered.append({"tag": tag, "question": pieces[0], "answer": answer, "date": date.group(1) if date else None})
        else:
            waiting.append({"tag": tag, "text": body})
    return waiting, answered


def open_questions(text: str) -> list:
    """Questions still open; a checked or struck-through one is settled."""
    found = []
    for lines in list_items(text):
        if re.match(r"^\s*(?:[-*]|\d+[.)])\s+(?:\[[xX]\]|~~)", lines[0]):
            continue
        question = shown(join_lines(lines))
        if not is_empty(question):
            found.append(question)
    return found


def parse_current(text: str) -> dict:
    lines = text.split("\n")
    head = lines[:next((i for i, l in enumerate(lines) if l.startswith("## ")), len(lines))]
    raw = status_field(head) or status_field(lines) or ""
    keyword, _ = normalize_status(raw, "current")
    # Without Part: and Slice: lines, a live status often names them: "active — part-013 slice-B".
    fallback = "" if keyword == "planning-only" else raw
    part_text, slice_text = field(head, simple_field("part")), field(head, simple_field("slice"))
    part = PART_KEY.search(fallback if part_text is None else "" if is_empty(part_text) else part_text)
    slice_ = SLICE_ID.search(fallback if slice_text is None else slice_text)
    parts = sections(text)
    scope = []
    for item in list_items(find_section(parts, "allowed"), CHECKBOX):
        box = CHECKBOX.match(item[0])
        if box:
            scope.append({"done": box.group(1) in "xX", "text": shown(join_lines([box.group(2)] + item[1:]))})
    waiting, answered = waiting_section(find_section(parts, "waiting on user", "等你處理"))
    manual = labelled(find_section(parts, "verification plan").split("\n"), "manual qa")
    incident = first_paragraph(find_section(parts, "recovery incident"))
    return {
        "status": keyword, "statusRaw": clean(raw), "part": part.group(0).lower() if part else None,
        "slice": slice_.group(0).lower() if slice_ else None, "sliceText": shown(slice_text),
        "goal": shown(first_paragraph(find_section(parts, "goal"))), "scope": scope, "waiting": waiting, "answered": answered,
        "hasWaiting": any(key.startswith(("waiting on user", "等你處理")) for key in parts),
        "blockers": bullets(find_section(parts, "current blockers", "blockers")),
        "manualQa": "" if is_empty(manual) else shown(manual), "incident": "" if is_empty(incident) else shown(incident),
        "lines": len(lines),
    }


def parse_incident(path: Path) -> dict:
    text = read_text(path)
    lines = text.split("\n")
    title = next((HEADING.match(l).group(2) for l in lines if HEADING.match(l)), path.stem)
    raw = status_field(lines) or ""
    name_date = DATE.search(path.stem)
    opened, resolved = (DATE.search(field(lines, simple_field(name)) or "") for name in ("opened", "resolved"))
    part = PART_KEY.search(field(lines, simple_field("part")) or path.stem)
    slice_ = SLICE_ID.search(field(lines, simple_field("slice")) or "") or re.search(r"slice-[A-Za-z0-9]+", path.stem, re.I)
    approval = first_paragraph(find_section(sections(text), "user approval required"))
    return {
        "title": shown(re.sub(r"^incident\s*[:：-]\s*", "", title, flags=re.I)),
        "status": normalize_status(raw, "incident")[0], "statusRaw": clean(raw),
        "opened": opened.group(1) if opened else (name_date.group(1) if name_date else None),
        "resolved": resolved.group(1) if resolved else None, "part": part.group(0).lower() if part else None,
        "slice": slice_.group(0).lower() if slice_ else None, "approval": "" if is_empty(approval) else shown(approval),
    }


def parse_backlog(text: str) -> list:
    """Items are the headings at the level that carries the ids; without ids, level 3, else level 2."""
    lines = text.split("\n")
    matches = (None if fenced else HEADING.match(line) for line, fenced in marked_lines(text))
    headings = [(i, len(m.group(1)), m.group(2)) for i, m in enumerate(matches) if m]
    with_id = Counter(level for _, level, heading in headings if level in (2, 3) and BACKLOG_ID.match(heading))
    item_level = with_id.most_common(1)[0][0] if with_id else 3 if any(level == 3 for _, level, _ in headings) else 2
    items = []
    section = ""
    for index, (start, level, heading) in enumerate(headings):
        if level < item_level:
            section = heading
        if level != item_level:
            continue
        end = next((i for i, l, _ in headings[index + 1:] if l <= level), len(lines))
        block = lines[start + 1:end]
        identity = BACKLOG_ID.match(heading)
        title = identity.group(2) if identity else heading
        kind, raw = field(block, simple_field("type|類型")), status_field(block)
        if item_level == 2 and not identity and raw is None and kind is None:
            continue  # a section heading, not an item
        if raw is None:
            title, raw = title_status(title)
            checked = next((m for m in map(CHECKED_LINE.match, [l for l in block if l.strip()][:3]) if m), None)
            if checked and not raw:
                raw = checked.group(1) if normalize_status(checked.group(1), "backlog")[0] else "done"
            elif not raw and normalize_status(section, "backlog")[0]:
                raw = section  # the item sits under a heading such as "## Deferred"
        raised = labelled(block, "raised|提出")
        raised_on, raised_part, raised_slice = DATE.search(raised), PART_KEY.search(raised), SLICE_ID.search(raised)
        seen: list = []
        seen_at = next((i for i, l in enumerate(block) if simple_field("seen").match(l)), len(block))
        for number, line in enumerate(block[seen_at:]):
            if number and not line.startswith((" ", "-", "*")):
                break
            seen += DATE.findall(line)
        summary = labelled(block, "summary|摘要") or first_paragraph("\n".join(l for l in block if not BACKLOG_FIELD.match(l)))
        items.append({
            "id": identity.group(1) if identity else "", "title": shown(title), "type": clean(kind).lower(),
            "status": normalize_status(raw, "backlog")[0], "statusRaw": clean(raw),
            "raised": raised_on.group(1) if raised_on else None,
            "raisedIn": f"{raised_part.group(0)}-{raised_slice.group(0)}".lower() if raised_part and raised_slice else "",
            "lastSeen": max(seen, default=None), "escalate": shown(labelled(block, "escalate when|升級條件")),
            "summary": shown(summary), "lines": [start, end],
        })
    return items


# --- done/ archive and dates ------------------------------------------------

def git_added_dates(root: Path) -> dict:
    """{path relative to root: first commit date} for .beacon/done, in one git call."""
    try:
        output = subprocess.run(
            ["git", "-C", str(root), "-c", "core.quotepath=off", "log", "--diff-filter=A", "--format=@@%as",
             "--name-only", "--relative", "--", ".beacon/done"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if output.returncode != 0:
        return {}
    dates, day = {}, None
    for line in output.stdout.splitlines():
        if line.startswith("@@"):
            day = line[2:].strip()
        elif line.strip() and day:
            dates[line.strip()] = day  # log is newest first, so the oldest commit wins
    return dates


def done_files(beacon: Path) -> tuple:
    """Snapshots {(part, id in the file name): path}, PART closing files and closed TODOs {part: path}."""
    snapshots: dict = {}
    closings: dict = {}
    todos: dict = {}
    for path in sorted((beacon / "done").rglob("*.md")):
        name = path.stem.lower()
        folder_part = next((PART_KEY.search(p) for p in reversed(path.parent.parts) if PART_KEY.search(p)), None)
        part = PART_KEY.search(name) or folder_part
        if not part or any(word in name for word in ATTACHMENT):
            continue
        key = part.group(0).lower()
        stem = SNAPSHOT_TAIL.sub("", name)
        slice_ = SLICE_ID.search(stem)
        label = slice_.group(0) if slice_ else stem[len(key) + 1:] if stem.startswith(f"{key}-") and "done" in name else ""
        if not slice_ and "todo" in name:
            todos.setdefault(key, path)
        elif not slice_ and stem in ("part", key, f"current-{key}", path.parent.name.lower()):
            closings.setdefault(key, path)
        elif label and ((key, label) not in snapshots or "todo" in snapshots[key, label].stem.lower()):
            snapshots[key, label] = path
    return snapshots, closings, todos


def archive_date(path: Path, root: Path, recorded, git_dates: dict) -> tuple:
    """(date, source) of an archived file. `recorded` is the finish date that PLAN or TODO states, if any."""
    head = read_head(path)
    labeled = LABELED_DATE.search(head)
    if labeled:
        end = head.find("\n", labeled.end())
        line = head[labeled.start():end if end >= 0 else len(head)]
        return labeled.group(1), "estimated" if re.search(r"estimated|推定", line, re.I) else "field"
    keyword, date = normalize_status(status_field(head.split("\n")), "slice")
    if date and (keyword == "done" or keyword in STOPPED):
        return date, "status"
    if recorded:
        return recorded, "status"
    for line in head.split("\n"):
        date = DATE.search(line)
        if date and not STATUS_FIELD.match(line) and not NOT_FINISH_DATE.search(line):
            return date.group(1), "header"
    committed = git_dates.get(path.relative_to(root).as_posix())
    return (committed, "git") if committed else (None, "unknown")


def archive_title(path: Path) -> str:
    """A title for a snapshot that no TODO describes: its heading, else its goal, else the file name."""
    head = read_head(path)
    heading = next((m.group(2) for m in map(HEADING.match, head.split("\n")) if m), "")
    words = SLICE_ID.sub("", PART_KEY.sub("", clean(heading)))
    if re.search(r"\w", re.sub(r"\b(?:current|done|snapshot|final|closed|archive|todo)\b", "", words, flags=re.I)):
        return shown(heading)
    return shown(first_paragraph(find_section(sections(head), "goal"))) or path.stem


def match_id(wanted, known):
    """The known slice id that `wanted` names: the same one, the one it extends, or its only extension."""
    if not wanted or wanted in known:
        return wanted or None
    shorter = [k for k in known if wanted.startswith((f"{k}-", f"{k}."))]
    longer = [k for k in known if k.startswith((f"{wanted}-", f"{wanted}."))]
    return max(shorter, key=len) if shorter else longer[0] if len(longer) == 1 else None


# --- state ------------------------------------------------------------------

def load_state(root, as_format: int | None = None) -> dict:
    """The state of root/.beacon. `as_format` checks the files as if PLAN declared that format."""
    root = Path(root).resolve()
    beacon = root / ".beacon"
    if not beacon.is_dir():
        raise BeaconNotFound(f"No .beacon/ folder in {root}")
    warnings: list = []

    def relative(path) -> str:
        return path.relative_to(root).as_posix() if path else ""

    def warn(code, path, **detail):
        warnings.append({"code": code, "file": relative(path), **detail})

    def check_status(item, path, where):
        if item["statusRaw"] and not item["status"]:
            warn("unknown-status", path, where=where, raw=item["statusRaw"])

    plan_path, current_path, backlog_path = beacon / "PLAN.md", beacon / "CURRENT.md", beacon / "BACKLOG.md"
    plan = parse_plan(read_text(plan_path)) if plan_path.is_file() else {"format": 1, "goal": "", "parts": []}
    rules = as_format or plan["format"]
    snapshots, closings, closed_todos = done_files(beacon)
    git_dates = git_added_dates(root) if snapshots or closings or closed_todos else {}
    folders: dict = {}
    for folder in sorted((beacon / "parts").glob("*")) if (beacon / "parts").is_dir() else []:
        match = PART_KEY.search(folder.name)
        if folder.is_dir() and match:
            folders.setdefault(match.group(0).lower(), folder)

    # PARTs and their slices
    parts = []
    rows = {row["key"]: row for row in plan["parts"]}
    for key in list(rows) + sorted(set(folders) - set(rows)):
        row, folder = rows.get(key), folders.get(key)
        part = dict(row or {"key": key, "name": folder.name, "status": None, "statusRaw": "", "date": None, "goal": ""})
        check_status(part, plan_path, part["name"])
        if row is None:
            warn("part-not-in-plan", folder)
        elif folder is None and row["status"] in ("designing", "active"):
            warn("part-folder-missing", plan_path, where=row["name"])
        if not part["statusRaw"] and (key in closings or key in closed_todos):
            part["status"] = "done"  # nothing says so, but the whole PART is archived
        todo = folder / "TODO.md" if folder and (folder / "TODO.md").is_file() else None
        slices = parse_slices(read_text(todo), key) if todo else []
        if not slices and key in closed_todos:
            todo = closed_todos[key]
            slices = parse_slices(read_text(todo), key)
        for item in slices:
            check_status(item, todo, f"{item['part']}-{item['id']}")
        design = folder / "DESIGN.md" if folder and (folder / "DESIGN.md").is_file() else None
        undecided = sections(read_text(design)) if design and part["status"] != "done" else {}
        part.update(slices=slices, design=relative(design), todo=relative(todo),
                    questions=open_questions(find_section(undecided, "open questions", "待決", "未決")))
        parts.append(part)

    # CURRENT and the last verification result of its slice
    current = parse_current(read_text(current_path)) if current_path.is_file() else None
    result = None
    if current:
        check_status(current, current_path, "CURRENT")
        if current["lines"] > CURRENT_MAX_LINES:
            warn("current-long", current_path, lines=current["lines"], limit=CURRENT_MAX_LINES)
        known = [s["id"] for p in parts if p["key"] == current["part"] for s in p["slices"]]
        current["slice"] = match_id(current["slice"], known) or current["slice"]
        results_path = beacon / "verification" / "results.json"
        try:
            recorded = json.loads(read_text(results_path)).get("parts", {}) if results_path.is_file() else {}
        except (ValueError, AttributeError):
            recorded = {}
        for name, items in recorded.items() if isinstance(recorded, dict) else []:
            match = PART_KEY.search(name)
            if match and match.group(0).lower() == current["part"] and isinstance(items, dict):
                found = match_id(current["slice"], [key.lower() for key in items])
                result = next((v for key, v in items.items() if key.lower() == found and isinstance(v, dict)), None)

    # The user's answers: checked Waiting On User items in CURRENT and in archived snapshots, newest first
    decisions = [{**item, "path": relative(current_path)} for item in (current["answered"] if current else [])]
    for path in sorted((beacon / "done").rglob("*.md")) if (beacon / "done").is_dir() else []:
        text = read_text(path)
        if "waiting on user" in text.lower():
            for item in waiting_section(find_section(sections(text), "waiting on user", "等你處理"))[1]:
                if all((item["question"], item["answer"]) != (known["question"], known["answer"]) for known in decisions):
                    decisions.append({**item, "path": relative(path)})
    decisions.sort(key=lambda item: item["date"] or "", reverse=True)

    incidents = []
    for path in sorted((beacon / "incidents").glob("*.md")) if (beacon / "incidents").is_dir() else []:
        incident = parse_incident(path)
        incident["path"] = relative(path)
        check_status(incident, path, clean(incident["title"]))
        incidents.append(incident)

    backlog = []
    if backlog_path.is_file():
        text = read_text(backlog_path)
        backlog = parse_backlog(text)
        for item in backlog:
            check_status(item, backlog_path, item["id"] or clean(item["title"]))
        length = text.count("\n") + 1
        if length > BACKLOG_MAX_LINES:
            warn("backlog-long", backlog_path, lines=length, limit=BACKLOG_MAX_LINES)

    # Timeline: archived slices, closed PARTs, incidents and backlog items
    timeline: list = []
    undated: list = []
    slices_of = {part["key"]: {s["id"]: s for s in part["slices"]} for part in parts}
    claimed = set()
    for (part_key, label), path in sorted(snapshots.items(), key=lambda entry: entry[0][1] not in slices_of.get(entry[0][0], {})):
        known = slices_of.get(part_key, {})
        slice_id = match_id(label, known)  # exact names come first, so slice-007 is not taken by slice-007-recovery
        item = known[slice_id] if slice_id and (part_key, slice_id) not in claimed else None
        claimed.add((part_key, slice_id))
        shelved = "shelved" in path.stem.lower()
        if item and not item["statusRaw"]:
            item["status"] = "deferred" if shelved else "done"  # nothing says so, but it is archived
        status = item["status"] if item else "deferred" if shelved else None
        finished = status == "done" or status in STOPPED
        date, source = archive_date(path, root, item["date"] if item and finished else None, git_dates)
        if source not in ("field", "estimated"):
            undated.append(path)
        timeline.append({
            "date": date, "source": source, "kind": "slice-stopped" if status in STOPPED else "slice-done", "part": part_key,
            "slice": slice_id if item else label, "title": (item or {}).get("title") or archive_title(path), "path": relative(path),
        })
    for part in parts:  # finished slices without an archive of their own
        for item in part["slices"]:
            if item["status"] != "done" or (part["key"], item["id"]) in claimed:
                continue
            if rules >= 2 and part["status"] in ("planned", "designing", "active", "blocked"):  # closed PARTs are history
                warn("done-not-archived", root / part["todo"], where=f"{part['key']}-{item['id']}")
            if item["date"]:
                timeline.append({"date": item["date"], "source": "status", "kind": "slice-done", "part": part["key"],
                                 "slice": item["id"], "title": item["title"] or item["id"], "path": part["todo"], "lines": item["lines"]})
    for part in parts:
        path = closed_todos.get(part["key"]) or closings.get(part["key"])
        if part["status"] != "done" and not (path and part["status"] is None):
            continue
        stated = part["date"] if part["status"] == "done" else None
        date, source = archive_date(path, root, stated, git_dates) if path else (stated, "status" if stated else "unknown")
        if path and source not in ("field", "estimated"):
            undated.append(path)
        slice_dates = [e["date"] for e in timeline if e["part"] == part["key"] and e["kind"] == "slice-done" and e["date"]]
        if slice_dates and source not in ("field", "status", "estimated"):
            date, source = max(slice_dates), "slices"
        timeline.append({"date": date, "source": source, "kind": "part-done", "part": part["key"], "slice": None,
                         "title": part["name"], "path": relative(path)})
    item = slices_of.get(current["part"], {}).get(current["slice"]) if current and current["status"] in LIVE else None
    if item and item["status"] and item["status"] not in LIVE:
        warn("current-mismatch", current_path, where=f"{current['part']}-{item['id']}", raw=item["statusRaw"] or item["status"])
    for part in parts:  # statuses that contradict each other
        for item in part["slices"]:
            if item["status"] in OPEN and ((part["key"], item["id"]) in claimed or part["status"] == "done"):
                code = "archived-not-done" if (part["key"], item["id"]) in claimed else "open-slice-in-done-part"
                warn(code, root / part["todo"], where=f"{part['key']}-{item['id']}", raw=item["statusRaw"])
    if undated and rules >= 2:
        for path in sorted(set(undated)):
            warn("done-missing-completed", path)
    elif undated:
        warn("done-missing-completed-many", None, count=len(set(undated)))
    for incident in incidents:
        for kind, day in (("incident-open", incident["opened"]), ("incident-resolved", incident["resolved"])):
            if day:
                timeline.append({"date": day, "source": "field", "kind": kind,
                                 **{key: incident[key] for key in ("part", "slice", "title", "path")}})
    for item in backlog:
        if item["raised"]:
            timeline.append({"date": item["raised"], "source": "field", "kind": "backlog-raised", "part": None, "slice": None,
                             "title": f"{item['id']} {item['title']}".strip(), "path": relative(backlog_path),
                             "lines": item["lines"]})
    order = ("part-done", "slice-done", "slice-stopped", "incident-resolved", "incident-open", "backlog-raised")
    timeline.sort(key=lambda e: (e["date"] or "", -order.index(e["kind"]), e["part"] or "", e["slice"] or ""), reverse=True)

    if rules < 2:
        warn("format-1", plan_path if plan_path.is_file() else None)
    all_slices = [s for part in parts for s in part["slices"]]
    return {
        "name": root.name, "root": str(root), "format": plan["format"], "goal": plan["goal"], "parts": parts,
        "current": current, "result": result, "decisions": decisions, "incidents": incidents, "backlog": backlog, "timeline": timeline,
        "warnings": warnings,
        "stats": {
            "parts": len(parts), "partsDone": sum(p["status"] == "done" for p in parts),
            "slices": len(all_slices), "slicesDone": sum(s["status"] == "done" for s in all_slices),
            "openIncidents": sum(i["status"] not in ("resolved", "abandoned") for i in incidents),
        },
    }
