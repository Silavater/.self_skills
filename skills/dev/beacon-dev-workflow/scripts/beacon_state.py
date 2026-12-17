"""Read a project's .beacon/ Markdown into one plain dictionary. Nothing is written.

Python 3.8+, standard library only. beacon_view.py renders the result; warnings carry
codes, so other tools (such as a future state checker) can reuse them.

  from beacon_state import load_state
  state = load_state(Path("."))

The Markdown is the authority. Real projects drift from the templates, so parsing is
lenient: an unknown status keeps its original text and adds a warning instead of failing.
"""
from __future__ import annotations

import json
import re
import subprocess
from itertools import islice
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
    "in-progress": "active", "ongoing": "active", "doing": "active", "started": "active",
    "paused": "deferred", "postponed": "deferred", "on-hold": "deferred", "parked": "deferred",
    "idle": "planning-only", "inactive": "planning-only",
    "todo": "planned", "queued": "planned", "pending": "planned", "proposed": "planned", "placeholder": "planned",
    "fixed": "resolved", "solved": "resolved", "recorded": "open",
    "promoted-to-plan": "promoted", "cancelled": "dropped", "canceled": "dropped", "wontfix": "dropped",
}
CHINESE = (
    ("擱置", "deferred"), ("暫停", "deferred"), ("延後", "deferred"), ("暫緩", "deferred"),
    ("觀察", "observing"), ("進行中", "active"), ("已完成", "done"), ("完成", "done"), ("結案", "done"),
    ("卡住", "blocked"), ("待分類", "triage"), ("待提案", "triage"), ("登記", "triage"), ("排入", "promoted"),
    ("規劃", "planned"), ("計畫", "planned"), ("放棄", "abandoned"),
)
NEGATIONS = ("未", "不", "沒", "沒有", "尚未")
# A keyword that is valid for one artifact, read in the place of another.
ADAPT = {
    ("incident", "done"): "resolved", ("incident", "active"): "open", ("incident", "triage"): "open",
    ("current", "done"): "planning-only", ("current", "planned"): "planning-only", ("current", "designing"): "planning-only",
    ("part", "planning-only"): "designing", ("part", "ready"): "planned", ("part", "recovering"): "active",
    ("slice", "planning-only"): "planned", ("slice", "designing"): "planned",
    ("backlog", "open"): "triage", ("backlog", "planned"): "promoted", ("backlog", "active"): "promoted",
    ("backlog", "abandoned"): "dropped", ("backlog", "resolved"): "done",
}

DATE = re.compile(r"(?<!\d)(20\d\d-\d\d-\d\d)(?!\d)")
PART_KEY = re.compile(r"part-\d+(?:\.\d+)?[A-Za-z]?(?![A-Za-z0-9])", re.I)
SLICE_ID = re.compile(r"slice-[A-Za-z0-9]+(?:\.\d+)?", re.I)
SLICE_HEADING = re.compile(
    r"^(#{2,5})\s+(?:\*\*)?(?:(part-\d+(?:\.\d+)?[A-Za-z]?)-)?(slice-[A-Za-z0-9]+(?:\.\d+)?)\b(?:\*\*)?\s*[:：—–-]*\s*(.*)$",
    re.I,
)
STATUS_FIELD = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*)?(?:(?:status|state)(?:\*\*)?\s*|狀態[^:：\n]{0,40})[:：]\s*(.*?)\s*$", re.I
)
LABELED_DATE = re.compile(
    r"^\s*(?:[-*]\s+)?(?:\*\*)?(?:completed|closed|finished|archived|done|date|完成|結案|封存|歸檔|日期)"
    r"[^:：\n]{0,20}[:：][^\n]*?(20\d\d-\d\d-\d\d)", re.I | re.M,
)
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
CHECKBOX = re.compile(r"^\s*[-*]\s+\[([ xX])\]\s*(.*)$")
BACKLOG_ID = re.compile(r"^(?:\*\*)?([A-Za-z]{1,12}-?\d+[A-Za-z]?)(?:\*\*)?\s*[:：.)、—–-]*\s*(.*)$")
NOT_SLICE_SNAPSHOT = ("verification", "evidence", "report", "todo", "design", "record", "incident")
EMPTY_WORDS = {"none", "none.", "n/a", "-", "無", "沒有", "no", "nothing"}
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
    """Drop Markdown emphasis and code marks, keep the words."""
    return re.sub(r"\*\*|__|`", "", text or "").strip()


def is_empty(text: str) -> bool:
    return clean(text).strip("。.").lower() in EMPTY_WORDS or not clean(text)


def unfenced_lines(text: str):
    """Lines outside ``` fences, so headings inside code samples are ignored."""
    fenced = False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if not fenced:
            yield line


def sections(text: str) -> dict:
    """{lowercase level-2 heading: body} for a Markdown file."""
    result: dict = {}
    title = ""
    for line in unfenced_lines(text):
        match = HEADING.match(line)
        if match and len(match.group(1)) == 2:
            title = clean(match.group(2)).lower()
            result.setdefault(title, [])
        elif title:
            result[title].append(line)
    return {key: "\n".join(body).strip("\n") for key, body in result.items()}


def find_section(parts: dict, *starts: str) -> str:
    for key, body in parts.items():
        if any(key.startswith(start) for start in starts):
            return body
    return ""


def first_paragraph(text: str) -> str:
    lines = []
    for line in text.split("\n"):
        if line.strip():
            lines.append(line.strip())
        elif lines:
            break
    return " ".join(lines)


def bullets(text: str) -> list:
    items = [re.sub(r"^\s*[-*]\s+", "", line).strip() for line in text.split("\n") if re.match(r"^\s*[-*]\s+", line)]
    if not items and text.strip():
        items = [first_paragraph(text)]
    return [item for item in items if not is_empty(item)]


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


# --- status -----------------------------------------------------------------

def normalize_status(raw: str, kind: str):
    """(canonical keyword or None, date in the text or None) for a raw status text."""
    date = DATE.search(raw or "")
    date = date.group(1) if date else None
    text = re.sub(r"^[^\w一-鿿]+", "", clean(raw))
    if not text:
        return None, date
    lowered = text.lower()
    token = re.split(r"[\s,，;；:：。（(—–/|]", text, maxsplit=1)[0].strip("-").lower()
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
    if keyword is None:
        return None, date
    if keyword not in KEYWORDS[kind]:
        keyword = ADAPT.get((kind, keyword))
    return keyword, date


def field(lines, pattern) -> str | None:
    for line in lines:
        match = pattern.match(line)
        if match:
            return match.group(1)
    return None


def simple_field(name: str):
    return re.compile(rf"^\s*(?:[-*]\s+)?(?:\*\*)?(?:{name})(?:\*\*)?\s*[:：]\s*(.*?)\s*$", re.I)


# --- artifacts --------------------------------------------------------------

def parse_plan(text: str) -> dict:
    plan = {"format": 2 if re.search(r"^\s*Beacon format:\s*2\b", text, re.I | re.M) else 1,
            "goal": first_paragraph(find_section(sections(text), "project goal", "goal")), "parts": []}

    def take(rows, status_column, goal_column):
        for cells in rows:
            match = PART_KEY.match(clean(cells[0])) if cells else None
            if not match:
                continue
            raw = cells[status_column] if len(cells) > status_column else ""
            keyword, date = normalize_status(raw, "part")
            plan["parts"].append({
                "key": match.group(0).lower(), "name": clean(cells[0]), "status": keyword, "statusRaw": clean(raw),
                "date": date, "goal": clean(cells[goal_column]) if len(cells) > goal_column else "",
            })

    all_tables = list(tables(text))
    for rows in all_tables:
        header = [clean(cell).lower() for cell in rows[0]]
        if "status" in header:
            take(rows[1:], header.index("status"), header.index("goal") if "goal" in header else 2)
    if not plan["parts"]:
        for rows in all_tables:
            take(rows, 1, 2)
    unique, seen = [], set()
    for part in plan["parts"]:
        if part["key"] not in seen:
            seen.add(part["key"])
            unique.append(part)
    plan["parts"] = unique
    return plan


def parse_slices(text: str, part_key: str) -> list:
    """Slices from TODO headings, or from a closed PART's compact index table."""
    found, block = [], None
    goal_field = simple_field("goal")
    for line in unfenced_lines(text):
        heading = HEADING.match(line)
        match = SLICE_HEADING.match(line) if heading else None
        if match:
            block = {"level": len(match.group(1)), "part": (match.group(2) or part_key).lower(),
                     "id": match.group(3).lower(), "title": clean(match.group(4)), "lines": []}
            found.append(block)
        elif heading and block and len(heading.group(1)) <= block["level"]:
            block = None
        elif block:
            block["lines"].append(line)
    slices = []
    for block in found:
        raw = field(block["lines"], STATUS_FIELD)
        if raw is None and "✅" in block["title"]:
            raw = "done"
        goal = field(block["lines"], goal_field)
        if goal == "":
            after = block["lines"][next(i for i, l in enumerate(block["lines"]) if goal_field.match(l)) + 1:]
            goal = first_paragraph("\n".join(after))
        keyword, date = normalize_status(raw or "", "slice")
        slices.append({"part": block["part"], "id": block["id"], "title": block["title"], "status": keyword,
                       "statusRaw": clean(raw or ""), "date": date, "goal": clean(goal or "")})
    if slices:
        return slices
    for rows in tables(text):
        for cells in rows:
            match = re.match(r"^(?:(part-\d+(?:\.\d+)?[A-Za-z]?)-)?(slice-[A-Za-z0-9]+(?:\.\d+)?)\s*(.*)$",
                             clean(cells[0]) if cells else "", re.I)
            if match and len(cells) > 1:
                keyword, date = normalize_status(cells[1], "slice")
                slices.append({"part": (match.group(1) or part_key).lower(), "id": match.group(2).lower(),
                               "title": match.group(3), "status": keyword, "statusRaw": clean(cells[1]),
                               "date": date, "goal": ""})
    return slices


def parse_current(text: str) -> dict:
    lines = text.split("\n")
    head = lines[:next((i for i, l in enumerate(lines) if l.startswith("## ")), len(lines))]
    raw = field(head, STATUS_FIELD) or field(lines, STATUS_FIELD) or ""
    keyword, _ = normalize_status(raw, "current")
    part_text = field(head, simple_field("part")) or raw
    slice_text = field(head, simple_field("slice")) or raw
    part, slice_ = PART_KEY.search(part_text or ""), SLICE_ID.search(slice_text or "")
    parts = sections(text)
    boxes = [CHECKBOX.match(line) for line in find_section(parts, "allowed").split("\n")]
    scope = [{"done": box.group(1) in "xX", "text": clean(box.group(2))} for box in boxes if box]
    waiting = []
    for item in bullets(find_section(parts, "waiting on user", "等你處理")):
        match = re.match(r"^\[([\w-]+)\]\s*(.*)$", item, re.S)
        waiting.append({"tag": match.group(1).lower() if match else "", "text": match.group(2) if match else item})
    manual = field(find_section(parts, "verification plan").split("\n"), simple_field("manual qa"))
    incident = find_section(parts, "recovery incident").strip()
    return {
        "status": keyword, "statusRaw": clean(raw), "part": part.group(0).lower() if part else None,
        "slice": slice_.group(0).lower() if slice_ else None, "goal": clean(first_paragraph(find_section(parts, "goal"))),
        "scope": scope, "waiting": waiting, "blockers": bullets(find_section(parts, "current blockers", "blockers")),
        "manualQa": "" if manual is None or is_empty(manual) else clean(manual),
        "incident": "" if is_empty(incident) else clean(first_paragraph(incident)), "lines": len(lines),
    }


def parse_incident(path: Path) -> dict:
    text = read_text(path)
    lines = text.split("\n")
    title = next((HEADING.match(l).group(2) for l in lines if HEADING.match(l)), path.stem)
    raw = field(lines, STATUS_FIELD) or ""
    keyword, _ = normalize_status(raw, "incident")
    name_date = DATE.search(path.stem)
    opened, resolved = field(lines, simple_field("opened")), field(lines, simple_field("resolved"))
    opened, resolved = DATE.search(opened or ""), DATE.search(resolved or "")
    part = PART_KEY.search(field(lines, simple_field("part")) or path.stem)
    slice_ = SLICE_ID.search(field(lines, simple_field("slice")) or path.stem)
    approval = find_section(sections(text), "user approval required").strip()
    return {
        "title": re.sub(r"^incident\s*[:：-]\s*", "", clean(title), flags=re.I), "status": keyword, "statusRaw": clean(raw),
        "opened": opened.group(1) if opened else (name_date.group(1) if name_date else None),
        "resolved": resolved.group(1) if resolved else None, "part": part.group(0).lower() if part else None,
        "slice": slice_.group(0).lower() if slice_ else None,
        "approval": "" if is_empty(approval) else clean(first_paragraph(approval)),
    }


def parse_backlog(text: str) -> list:
    headings = [(i, HEADING.match(l)) for i, l in enumerate(text.split("\n"))]
    headings = [(i, m) for i, m in headings if m]
    level = 3 if any(len(m.group(1)) == 3 for _, m in headings) else 2
    lines = text.split("\n")
    items = []
    for index, (start, match) in enumerate(headings):
        if len(match.group(1)) != level:
            continue
        end = next((i for i, m in headings[index + 1:] if len(m.group(1)) <= level), len(lines))
        block = lines[start + 1:end]
        heading = clean(match.group(2))
        identity = BACKLOG_ID.match(heading)
        raw = field(block, STATUS_FIELD) or ""
        if not identity and not raw and field(block, simple_field("type")) is None:
            continue  # a section heading, not an item
        keyword, _ = normalize_status(raw, "backlog")
        raised = field(block, simple_field("raised|提出")) or ""
        seen_start = next((i for i, l in enumerate(block) if simple_field("seen").match(l)), None)
        seen_lines = []
        if seen_start is not None:
            for line in block[seen_start:]:
                if line.strip() or line.startswith((" ", "-", "*")):
                    if seen_lines and re.match(r"^[A-Z][\w ]{1,20}:", line):
                        break
                    seen_lines.append(line)
                elif seen_lines:
                    break
        seen_dates = DATE.findall("\n".join(seen_lines))
        summary = ""
        summary_at = next((i for i, l in enumerate(block) if simple_field("summary|摘要").match(l)), None)
        if summary_at is not None:
            inline = simple_field("summary|摘要").match(block[summary_at]).group(1)
            summary = inline or first_paragraph("\n".join(block[summary_at + 1:]))
        else:
            summary = next((l.strip() for l in block if l.strip() and not re.match(r"^\s*(?:[-*]\s+)?(?:\*\*)?[\w ]{1,16}(?:\*\*)?\s*[:：]", l)
                            and not STATUS_FIELD.match(l)), "")
        items.append({
            "id": identity.group(1) if identity else "", "title": identity.group(2) if identity else heading,
            "type": clean(field(block, simple_field("type")) or "").lower(), "status": keyword, "statusRaw": clean(raw),
            "raised": (DATE.search(raised).group(1) if DATE.search(raised) else None),
            "raisedIn": (SLICE_ID.search(raised) and PART_KEY.search(raised) and
                         f"{PART_KEY.search(raised).group(0).lower()}-{SLICE_ID.search(raised).group(0).lower()}") or "",
            "lastSeen": max(seen_dates) if seen_dates else None,
            "escalate": clean(field(block, simple_field("escalate when|升級條件")) or ""),
            "summary": clean(summary)[:240],
        })
    return items


# --- timeline ---------------------------------------------------------------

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


def file_date(path: Path, status_date, git_dates: dict, root: Path):
    head = read_head(path)
    labeled = LABELED_DATE.search(head)
    if labeled:
        return labeled.group(1), "field"
    anywhere = DATE.search(head)
    if anywhere:
        return anywhere.group(1), "header"
    if status_date:
        return status_date, "status"
    committed = git_dates.get(path.relative_to(root).as_posix())
    return (committed, "git") if committed else (None, "unknown")


def done_files(beacon: Path):
    """Slice snapshots {(part, slice): path} and archived PART TODOs {part: path}."""
    snapshots: dict = {}
    closed: dict = {}
    for path in sorted((beacon / "done").rglob("*.md")):
        name = path.stem.lower()
        folder_part = next((PART_KEY.search(p) for p in reversed(path.parent.parts) if PART_KEY.search(p)), None)
        part = PART_KEY.search(name) or folder_part
        if not part:
            continue
        part_key = part.group(0).lower()
        if "todo" in name:
            closed.setdefault(part_key, path)
            continue
        slice_ = SLICE_ID.search(name)
        if not slice_ or any(word in name for word in NOT_SLICE_SNAPSHOT):
            continue
        key = (part_key, slice_.group(0).lower())
        if key not in snapshots or ("done" in name and "done" not in snapshots[key].stem.lower()):
            snapshots[key] = path
    return snapshots, closed


# --- state ------------------------------------------------------------------

def load_state(root) -> dict:
    root = Path(root).resolve()
    beacon = root / ".beacon"
    if not beacon.is_dir():
        raise BeaconNotFound(f"No .beacon/ folder in {root}")
    warnings: list = []

    def warn(code, path, **detail):
        warnings.append({"code": code, "file": path.relative_to(root).as_posix() if path else "", **detail})

    plan_path, current_path, backlog_path = beacon / "PLAN.md", beacon / "CURRENT.md", beacon / "BACKLOG.md"
    plan = parse_plan(read_text(plan_path)) if plan_path.is_file() else {"format": 1, "goal": "", "parts": []}
    for part in plan["parts"]:
        if part["statusRaw"] and not part["status"]:
            warn("unknown-status", plan_path, where=part["name"], raw=part["statusRaw"])

    snapshots, closed = done_files(beacon)
    folders = {}
    for folder in sorted((beacon / "parts").glob("*")) if (beacon / "parts").is_dir() else []:
        match = PART_KEY.search(folder.name)
        if folder.is_dir() and match:
            folders.setdefault(match.group(0).lower(), folder)

    parts = []
    planned_keys = [part["key"] for part in plan["parts"]]
    for key in planned_keys + [k for k in sorted(folders) if k not in planned_keys]:
        row = next((p for p in plan["parts"] if p["key"] == key), None)
        folder = folders.get(key)
        todo = folder / "TODO.md" if folder else None
        slices = parse_slices(read_text(todo), key) if todo and todo.is_file() else []
        if not slices and key in closed:
            todo = closed[key]
            slices = parse_slices(read_text(todo), key)
        for item in slices:
            if item["statusRaw"] and not item["status"]:
                warn("unknown-status", todo, where=f"{item['part']}-{item['id']}", raw=item["statusRaw"])
        if row is None:
            warn("part-not-in-plan", folder)
        elif folder is None and row["status"] in ("designing", "active"):
            warn("part-folder-missing", plan_path, where=row["name"])
        design = folder / "DESIGN.md" if folder else None
        parts.append({
            "key": key, "name": (row["name"] if row else None) or (folder.name if folder else key),
            "status": row["status"] if row else None, "statusRaw": row["statusRaw"] if row else "",
            "date": row["date"] if row else None, "goal": row["goal"] if row else "", "slices": slices,
            "design": design.relative_to(root).as_posix() if design and design.is_file() else "",
            "todo": todo.relative_to(root).as_posix() if todo and todo.is_file() else "",
        })

    current = parse_current(read_text(current_path)) if current_path.is_file() else None
    if current:
        if current["statusRaw"] and not current["status"]:
            warn("unknown-status", current_path, where="CURRENT", raw=current["statusRaw"])
        if current["lines"] > CURRENT_MAX_LINES:
            warn("current-long", current_path, lines=current["lines"], limit=CURRENT_MAX_LINES)

    result = None
    results_path = beacon / "verification" / "results.json"
    if current and current["part"] and current["slice"] and results_path.is_file():
        try:
            recorded = json.loads(read_text(results_path)).get("parts", {})
        except (ValueError, AttributeError):
            recorded = {}
        for part_name, items in recorded.items():
            match = PART_KEY.search(part_name)
            if match and match.group(0).lower() == current["part"] and isinstance(items, dict):
                result = next((r for s, r in items.items() if SLICE_ID.search(s) and
                               SLICE_ID.search(s).group(0).lower() == current["slice"]), None)

    incidents = []
    for path in sorted((beacon / "incidents").glob("*.md")) if (beacon / "incidents").is_dir() else []:
        incident = parse_incident(path)
        incident["path"] = path.relative_to(root).as_posix()
        if incident["statusRaw"] and not incident["status"]:
            warn("unknown-status", path, where=incident["title"], raw=incident["statusRaw"])
        incidents.append(incident)

    backlog = []
    if backlog_path.is_file():
        text = read_text(backlog_path)
        backlog = parse_backlog(text)
        for item in backlog:
            if item["statusRaw"] and not item["status"]:
                warn("unknown-status", backlog_path, where=item["id"] or item["title"], raw=item["statusRaw"])
        lines = text.count("\n") + 1
        if lines > BACKLOG_MAX_LINES:
            warn("backlog-long", backlog_path, lines=lines, limit=BACKLOG_MAX_LINES)

    git_dates = git_added_dates(root) if snapshots or closed else {}
    titles = {(s["part"], s["id"]): s for part in parts for s in part["slices"]}
    timeline = []
    missing = []
    for (part_key, slice_id), path in snapshots.items():
        known = titles.get((part_key, slice_id))
        date, source = file_date(path, known["date"] if known else None, git_dates, root)
        if source != "field":
            missing.append(path)
        title = known["title"] if known and known["title"] else ""
        if not title:
            heading = next((HEADING.match(l) for l in read_head(path).split("\n") if HEADING.match(l)), None)
            title = clean(heading.group(2)) if heading else path.stem
        timeline.append({"date": date, "source": source, "kind": "slice-done", "part": part_key, "slice": slice_id,
                         "title": title, "path": path.relative_to(root).as_posix()})
    for part in parts:
        path = closed.get(part["key"])
        if part["status"] != "done" and path is None:
            continue
        date, source = file_date(path, part["date"], git_dates, root) if path else (part["date"], "plan" if part["date"] else "unknown")
        if date is None:
            slice_dates = [e["date"] for e in timeline if e["part"] == part["key"] and e["kind"] == "slice-done" and e["date"]]
            if slice_dates:
                date, source = max(slice_dates), "slices"
        if path and source != "field":
            missing.append(path)
        timeline.append({"date": date, "source": source, "kind": "part-done", "part": part["key"], "slice": None,
                         "title": part["name"], "path": path.relative_to(root).as_posix() if path else ""})
    if missing:
        if plan["format"] >= 2:
            for path in sorted(set(missing)):
                warn("done-missing-completed", path)
        else:
            warn("done-missing-completed-many", None, count=len(set(missing)))
    for incident in incidents:
        where = {"part": incident["part"], "slice": incident["slice"], "title": incident["title"], "path": incident["path"]}
        if incident["opened"]:
            timeline.append({"date": incident["opened"], "source": "field", "kind": "incident-open", **where})
        if incident["resolved"]:
            timeline.append({"date": incident["resolved"], "source": "field", "kind": "incident-resolved", **where})
    for item in backlog:
        if item["raised"]:
            timeline.append({"date": item["raised"], "source": "field", "kind": "backlog-raised", "part": None, "slice": None,
                             "title": f"{item['id']} {item['title']}".strip(), "path": backlog_path.relative_to(root).as_posix()})
    order = {"part-done": 0, "slice-done": 1, "incident-resolved": 2, "incident-open": 3, "backlog-raised": 4}
    timeline.sort(key=lambda e: (e["date"] or "", -order[e["kind"]], e["part"] or "", e["slice"] or ""), reverse=True)

    if plan["format"] < 2:
        warn("format-1", plan_path if plan_path.is_file() else None)
    all_slices = [s for part in parts for s in part["slices"]]
    return {
        "name": root.name, "root": str(root), "format": plan["format"], "goal": plan["goal"], "parts": parts,
        "current": current, "result": result, "incidents": incidents, "backlog": backlog, "timeline": timeline,
        "warnings": warnings,
        "stats": {
            "parts": len(parts), "partsDone": sum(p["status"] == "done" for p in parts),
            "slices": len(all_slices), "slicesDone": sum(s["status"] == "done" for s in all_slices),
            "openIncidents": sum(i["status"] not in ("resolved", "abandoned") for i in incidents),
        },
    }
