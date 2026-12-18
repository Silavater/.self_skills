#!/usr/bin/env python3
"""Draw the Beacon scenario flowcharts for people.

The structure of each flowchart comes from the agents' playbook,
skills/dev/beacon-dev-workflow/references/scenarios.md (English, the authority); the words come
from doc/BEACON_SCENARIOS.md (Traditional Chinese). The two must agree step by step: same numbers,
same kind of step, same targets. The script writes doc/beacon-scenarios/beacon-scenarios.drawio,
one page per scenario, and exports each changed page to Sxx.svg with the draw.io desktop app.

  python doc/beacon-scenarios/build.py           rebuild the .drawio and the SVGs that changed
  python doc/beacon-scenarios/build.py --check   check only; exit code 1 when something is off

Python 3.8+, standard library only. Set DRAWIO_APP when draw.io is not in its default place.
"""
from __future__ import annotations

import argparse
import html
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
ENGLISH = REPO / "skills" / "dev" / "beacon-dev-workflow" / "references" / "scenarios.md"
CHINESE = REPO / "doc" / "BEACON_SCENARIOS.md"
DRAWIO = HERE / "beacon-scenarios.drawio"
APPS = (os.environ.get("DRAWIO_APP", ""), r"C:\Program Files\draw.io\draw.io.exe", "drawio", "draw.io")

SECTION = re.compile(r"^## (S\d\d) (.+?)\s*$", re.M)
STEP = re.compile(r"^(\d+)\. (.+)$")
TARGETS = {
    "en": re.compile(r"^(?:(S\d\d)(?: step (\d+))?(?:, then step (\d+))?|step (\d+)|(stop)|(done))$"),
    "zh": re.compile(r"^(?:(S\d\d)(?: 第 (\d+) 步)?(?:，回來接第 (\d+) 步)?|第 (\d+) 步|(停下)|(結束))$"),
}

# Layout, in pixels
MAIN_X, MAIN_W, SIDE_W, GAP, LINE = 60, 300, 240, 34, 18
SIDE_X = MAIN_X + MAIN_W + 70
LANE_LEFT, LANE_RIGHT, LANE_STEP = MAIN_X - 24, SIDE_X + SIDE_W + 34, 14
ENTRY = 0.82  # arrows that come around the column enter a box here on its top edge, clear of the boxes on its right
ENTRY_X = MAIN_X + int(MAIN_W * ENTRY)
TEXT = "html=0;whiteSpace=nowrap;fontSize=13;fontColor=#1f2937;fontFamily=Helvetica;"
STYLES = {
    "start": "rounded=1;arcSize=45;fillColor=#e8f5e9;strokeColor=#2e7d32;",
    "end": "rounded=1;arcSize=45;fillColor=#e8f5e9;strokeColor=#2e7d32;",
    "action": "rounded=1;arcSize=10;fillColor=#ffffff;strokeColor=#64748b;",
    "decision": "rhombus;fillColor=#fff8e1;strokeColor=#d97706;",
    "link": "rounded=1;arcSize=18;fillColor=#e3f2fd;strokeColor=#1e88e5;",
    "stop": "rounded=1;arcSize=18;fillColor=#fff3e0;strokeColor=#ef6c00;",
}
EDGE = ("edgeStyle=none;rounded=1;endArrow=block;endFill=1;endSize=6;strokeColor=#475569;strokeWidth=1.5;"
        "fontSize=12;fontColor=#1f2937;labelBackgroundColor=#ffffff;html=0;")
CLOSING = set("，。、；：？！）」』%")


# --- reading ----------------------------------------------------------------

def read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")


def field(lines: list, name: str) -> str:
    return next((line[len(name):].strip() for line in lines if line.startswith(name)), "")


def scenarios(text: str, when: str, done: str) -> dict:
    """{id: {"title", "when", "done", "numbers", "steps"}} for one language."""
    found = {}
    pieces = SECTION.split(text)
    for at in range(1, len(pieces), 3):
        sid, title, lines = pieces[at], pieces[at + 1], pieces[at + 2].split("\n")
        steps = [STEP.match(line) for line in lines]
        found[sid] = {"title": title, "when": field(lines, when), "done": field(lines, done),
                      "numbers": [int(m.group(1)) for m in steps if m], "steps": [m.group(2) for m in steps if m]}
    return found


def split_step(text: str, language: str) -> tuple:
    """(kind, words, target): kind is action, decision, act-jump, or jump; target is a tuple or None."""
    hidden = re.sub(r"`[^`]*`", lambda m: "\0" * len(m.group(0)), text)  # an arrow inside code is an example
    at = hidden.find("→")
    if at < 0:
        return "action", text, None
    head, tail = text[:at].strip(), text[at + 1:].strip().rstrip("。.")
    match = TARGETS[language].match(tail)
    if not match:
        raise ValueError(f"cannot read the target {tail!r}")
    scenario, at_step, back, local, stop, done = match.groups()
    if stop:
        target = ("stop",)
    elif done:
        target = ("done",)
    elif local:
        target = ("step", int(local))
    elif back:
        target = ("call", scenario, int(at_step or 1), int(back))
    else:
        target = ("go", scenario, int(at_step or 1))
    question = head.startswith("If ") if language == "en" else head.endswith(("？", "?"))
    return ("jump" if not head else "decision" if question else "act-jump"), head, target


def load() -> tuple:
    """(Chinese scenarios with parsed steps, Chinese titles, problems)."""
    english = scenarios(read(ENGLISH), "When: ", "Done when: ")
    text = read(CHINESE)
    chinese = scenarios(text, "時機：", "完成：")
    titles = dict(re.findall(r"^\| (S\d\d) \| (.+?) \|$", text, re.M))
    problems = []
    if sorted(titles) != sorted(english):
        problems.append(f"the title table lists {sorted(titles)}, the playbook has {sorted(english)}")
    for sid, zh in chinese.items():
        en = english.get(sid)
        if en is None:
            problems.append(f"{sid}: not in the playbook")
            continue
        if titles.get(sid) != zh["title"]:
            problems.append(f"{sid}: the heading and the title table differ")
        if not zh["when"] or not zh["done"]:
            problems.append(f"{sid}: needs 時機： and 完成：")
        if zh["numbers"] != list(range(1, len(zh["numbers"]) + 1)) or len(zh["steps"]) != len(en["steps"]):
            problems.append(f"{sid}: {len(zh['steps'])} steps here, {len(en['steps'])} in the playbook")
            continue
        parsed = []
        for number, (zh_step, en_step) in enumerate(zip(zh["steps"], en["steps"]), 1):
            try:
                mine, theirs = split_step(zh_step, "zh"), split_step(en_step, "en")
            except ValueError as error:
                problems.append(f"{sid} step {number}: {error}")
                continue
            if (mine[0], mine[2]) != (theirs[0], theirs[2]):
                problems.append(f"{sid} step {number}: {mine[0]} {mine[2]} here, {theirs[0]} {theirs[2]} in the playbook")
            parsed.append(mine)
        zh["parsed"] = parsed
    return chinese, titles, problems


# --- drawing ----------------------------------------------------------------

def units(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


def wrap(text: str, width: int) -> list:
    """Lines of at most `width` units (a CJK character counts 2); ASCII words stay whole when they fit."""
    text = re.sub(r"\s+", " ", text.replace("`", "")).strip()
    lines, line = [], ""
    for token in re.findall(r"[!-~]+|\s|.", text):
        if token == " ":
            line += " " if line else ""
            continue
        while units(token) > width:  # a long path or name is cut
            room = max(1, width - units(line))
            lines, line, token = lines + [line + token[:room]], "", token[room:]
        if line and units(line + token) > width and token not in CLOSING:
            lines.append(line.rstrip())
            line = token
        else:
            line += token
    return lines + ([line.rstrip()] if line.strip() else [])


def esc(text: str) -> str:
    return html.escape(text, quote=True).replace("\n", "&#xa;")


class Page:
    def __init__(self):
        self.cells: list = []
        self.count = 0

    def new_id(self, prefix: str) -> str:
        self.count += 1
        return f"{prefix}{self.count}"

    def box(self, kind: str, words: str, x: int, y: int, width: int, height: int) -> str:
        cell = self.new_id("n")
        align = "align=left;spacingLeft=14;" if kind in ("action",) else "align=center;"
        self.cells.append(f'<mxCell id="{cell}" value="{esc(words)}" style="{STYLES[kind]}{TEXT}{align}verticalAlign=middle;" vertex="1" parent="1">'
                          f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}" as="geometry"/></mxCell>')
        return cell

    def edge(self, source: str, target: str, exit_: tuple, entry: tuple, points=(), label="", dashed=False, label_at=0.0) -> None:
        style = (EDGE + ("dashed=1;dashPattern=6 4;" if dashed else "")
                 + f"exitX={exit_[0]};exitY={exit_[1]};exitDx=0;exitDy=0;entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;")
        array = "".join(f'<mxPoint x="{x}" y="{y}"/>' for x, y in points)
        array = f'<Array as="points">{array}</Array>' if array else ""
        self.cells.append(f'<mxCell id="{self.new_id("e")}" value="{esc(label)}" style="{style}" edge="1" parent="1" source="{source}" target="{target}">'
                          f'<mxGeometry{f" x={chr(34)}{label_at}{chr(34)}" if label_at else ""} relative="1" as="geometry">{array}</mxGeometry></mxCell>')

    def text(self, words: str, x: int, y: int, width: int, height: int, extra: str = "") -> None:
        self.cells.append(f'<mxCell id="{self.new_id("t")}" value="{esc(words)}" style="text;{TEXT}align=left;verticalAlign=middle;{extra}" vertex="1" parent="1">'
                          f'<mxGeometry x="{x}" y="{y}" width="{width}" height="{height}" as="geometry"/></mxCell>')


def size(kind: str, words: str) -> tuple:
    """(lines, height) of a box; the main column is MAIN_W wide, side boxes SIDE_W."""
    width = {"decision": 22, "start": 32, "end": 32, "link": 26, "stop": 26}.get(kind, 34)
    lines = wrap(words, width)
    pad = {"decision": 50, "start": 24, "end": 24}.get(kind, 22)
    return lines, max(76 if kind == "decision" else 46, LINE * len(lines) + pad)


def target_words(target: tuple, titles: dict) -> tuple:
    """(box kind, words) for a box that stands for a target."""
    if target[0] == "stop":
        return "stop", "停下，等它發生；新的工作階段從 S02 接手"
    scenario = target[1]
    where = f"從第 {target[2]} 步接著做" if target[2] > 1 else ""
    return "link", f"→ {scenario} {titles.get(scenario, '')}" + (f"\n{where}" if where else "")


def draw(sid: str, info: dict, titles: dict) -> tuple:
    """(mxGraphModel XML, page width, page height) for one scenario."""
    page = Page()
    page.text(f"{sid} {info['title']}", MAIN_X - 30, 16, 600, 30, "fontSize=17;fontStyle=1;")
    steps = info["parsed"]
    # The main column: start, each step that is drawn, end. A bare "→ step N" or "→ done" is not drawn;
    # the arrow that reaches it goes on to its target.
    column = [("start", "時機：" + info["when"], None, None)]
    for number, (kind, words, target) in enumerate(steps, 1):
        if kind == "jump" and target[0] in ("step", "done"):
            column.append(("skip", "", target, number))
        elif kind == "jump":
            column.append(target_words(target, titles) + (target, number))
        else:
            column.append((kind, f"{number}. {words}", target, number))
    column.append(("end", "完成：" + info["done"], None, None))

    y, ids, rows = 60, {}, {}
    side = {}
    for index, (kind, words, target, number) in enumerate(column):
        if kind == "skip":
            continue
        lines, height = size(kind, words)
        row = height
        side_box = None
        if kind in ("decision", "act-jump") and target[0] in ("go", "call", "stop"):
            side_kind, side_words = target_words(target, titles)
            side_lines, side_height = size(side_kind, side_words)
            side_box = (side_kind, side_lines, side_height)
            row = max(row, side_height)
        top = y + (row - height) // 2
        cell = page.box(kind if kind in STYLES else "action", "\n".join(lines), MAIN_X, top, MAIN_W, height)
        ids[index], rows[index] = cell, (top, height)
        if side_box:
            side_kind, side_lines, side_height = side_box
            side_top = y + (row - side_height) // 2
            side[index] = (page.box(side_kind, "\n".join(side_lines), SIDE_X, side_top, SIDE_W, side_height), side_top, side_height)
        y += row + GAP

    def node_of(index: int) -> int:
        """The column index an arrow into `index` really ends at, following bare jumps."""
        kind, _, target, _ = column[index]
        if kind != "skip":
            return index
        return len(column) - 1 if target[0] == "done" else node_of(target[1])

    def middle(index: int) -> int:
        top, height = rows[index]
        return top + height // 2

    lanes = {"left": 0, "right": 0}
    end = len(column) - 1
    into_end: list = []  # (source cell, exit, points before the shared line, label)

    def above(index: int) -> int:
        return rows[index][0] - 12

    def lane_edge(source, target: int, label: str = "", dashed: bool = False, from_bottom: bool = False) -> None:
        """An arrow around the column: up on the left into the target's left side; otherwise down the right
        lane and into the target's top edge, so it never crosses the boxes to the right of the target."""
        cell, start_y = (source[0], source[1]) if isinstance(source, tuple) else (ids[source], middle(source))
        name = "left" if not isinstance(source, tuple) and not from_bottom and target < source else "right"
        x = LANE_LEFT - lanes[name] * LANE_STEP if name == "left" else LANE_RIGHT + lanes[name] * LANE_STEP
        lanes[name] += 1
        if name == "left":
            page.edge(cell, ids[target], (0, 0.5), (0, 0.5), [(x, start_y), (x, middle(target))], label, dashed)
            return
        if target == end and not dashed:  # joins the shared line into the end box
            lanes[name] -= 1
            if from_bottom:
                top, height = rows[source]
                below = top + height + 10
                into_end.append((cell, (0.5, 1), [(MAIN_X + MAIN_W // 2, below)], below, label))
            else:
                into_end.append((cell, (1, 0.5), [], start_y, label))
            return
        into = [(x, above(target)), (ENTRY_X, above(target))]
        if from_bottom:
            top, height = rows[source]
            below = top + height + 10
            page.edge(cell, ids[target], (0.5, 1), (ENTRY, 0), [(MAIN_X + MAIN_W // 2, below), (x, below)] + into, label, dashed)
        else:
            page.edge(cell, ids[target], (1, 0.5), (ENTRY, 0), [(x, start_y)] + into, label, dashed)

    for index, (kind, words, target, number) in enumerate(column):
        if kind in ("skip", "end"):
            continue
        no = "否" if kind == "decision" else ""
        if kind in ("start", "action", "decision"):  # the work falls through to the next step
            following = node_of(index + 1)
            drawn = next(i for i in range(index + 1, len(column)) if column[i][0] != "skip")
            if following == drawn:
                page.edge(ids[index], ids[following], (0.5, 1), (0.5, 0), label=no)
            else:
                lane_edge(index, following, no, from_bottom=True)
        if target is None:
            continue
        yes = "是" if kind == "decision" else ""
        if index in side:  # a box to the right: another scenario, or a pause
            cell, side_top, side_height = side[index]
            page.edge(ids[index], cell, (1, 0.5), (0, 0.5), label=yes)
            if target[0] == "call":
                back = node_of(target[3])
                if back == index + 1:
                    page.edge(cell, ids[back], (0.5, 1), (ENTRY, 0), [(SIDE_X + SIDE_W // 2, above(back)), (ENTRY_X, above(back))], "回來", dashed=True)
                else:
                    lane_edge((cell, side_top + side_height // 2), back, "回來", dashed=True)
            if target[0] == "go" and kind == "act-jump":  # handing the work over finishes this section
                lane_edge((cell, side_top + side_height // 2), len(column) - 1)
        elif kind == "link" and target[0] == "call":  # a bare "→ S##, then step N" drawn in the column
            lane_edge(index, node_of(target[3]), "回來", dashed=True, from_bottom=True)
        elif kind == "link":  # a bare "→ S##": the section ends with the handover
            end = len(column) - 1
            drawn = next(i for i in range(index + 1, len(column)) if column[i][0] != "skip")
            if drawn == end:
                page.edge(ids[index], ids[end], (0.5, 1), (0.5, 0))
            else:
                lane_edge(index, end, from_bottom=True)
        elif target[0] in ("step", "done") and kind in ("decision", "act-jump"):
            goal = node_of(target[1]) if target[0] == "step" else len(column) - 1
            lane_edge(index, goal, yes)

    bus = LANE_RIGHT + lanes["right"] * LANE_STEP
    for cell, exit_, points, level, label in into_end:
        page.edge(cell, ids[end], exit_, (ENTRY, 0), points + [(bus, level), (bus, above(end)), (ENTRY_X, above(end))],
                  label, label_at=-0.8 if label else 0.0)
    if into_end:
        lanes["right"] += 1

    # legend
    legend_y = y + 6
    x = MAIN_X - 30
    for kind, words in (("action", "步驟"), ("decision", "判斷"), ("link", "接到別的情境"), ("stop", "停下等待"), ("start", "起點與完成")):
        page.box(kind, "", x, legend_y + 4, 28, 18)
        page.text(words, x + 34, legend_y, units(words) * 7 + 12, 26, "fontSize=12;")
        x += 34 + units(words) * 7 + 26
    page.cells.append(f'<mxCell id="{page.new_id("e")}" value="做完再回來" style="{EDGE}dashed=1;dashPattern=6 4;fontSize=12;labelPosition=right;align=left;spacingLeft=6;" edge="1" parent="1">'
                      f'<mxGeometry relative="1" as="geometry"><mxPoint x="{x}" y="{legend_y + 13}" as="sourcePoint"/>'
                      f'<mxPoint x="{x + 36}" y="{legend_y + 13}" as="targetPoint"/></mxGeometry></mxCell>')
    width = max(LANE_RIGHT + 40 + LANE_STEP * lanes["right"], x + 140)
    height = legend_y + 50
    model = (f'<mxGraphModel dx="{width}" dy="{height}" grid="0" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" '
             f'page="1" pageScale="1" pageWidth="{width}" pageHeight="{height}" background="#ffffff" math="0" shadow="0">'
             f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>{"".join(page.cells)}</root></mxGraphModel>')
    return model, width, height


def document(chinese: dict, titles: dict) -> tuple:
    """(.drawio text, {id: page XML})."""
    pages = {sid: draw(sid, chinese[sid], titles)[0] for sid in sorted(chinese)}
    body = "".join(f'\n  <diagram id="{sid}" name="{esc(sid + " " + chinese[sid]["title"])}">\n    {xml}\n  </diagram>'
                   for sid, xml in pages.items())
    return f'<mxfile host="doc/beacon-scenarios/build.py" type="device">{body}\n</mxfile>\n', pages


def old_pages() -> dict:
    if not DRAWIO.is_file():
        return {}
    return {sid: xml.strip() for sid, xml in re.findall(r'<diagram id="(S\d\d)"[^>]*>(.*?)</diagram>', read(DRAWIO), re.S)}


def export(index: int, svg: Path) -> None:
    app = next((a for a in APPS if a and (Path(a).is_file() or shutil.which(a))), None)
    if app is None:
        raise SystemExit("draw.io desktop not found; install it or set DRAWIO_APP")
    subprocess.run([app, "--export", "--format", "svg", "--page-index", str(index), "--border", "12",
                    "--output", str(svg), str(DRAWIO)], check=True, capture_output=True, timeout=300)


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Draw the Beacon scenario flowcharts.")
    parser.add_argument("--check", action="store_true", help="only check that the texts agree and the drawings are current")
    args = parser.parse_args(argv)
    chinese, titles, problems = load()
    if not problems:
        text, pages = document(chinese, titles)
        if args.check:
            if not DRAWIO.is_file() or read(DRAWIO) != text:
                problems.append("beacon-scenarios.drawio is out of date; run build.py")
            problems += [f"{sid}.svg is missing; run build.py" for sid in pages if not (HERE / f"{sid}.svg").is_file()]
        else:
            before = old_pages()
            DRAWIO.write_text(text, encoding="utf-8", newline="\n")
            for index, (sid, xml) in enumerate(pages.items()):
                svg = HERE / f"{sid}.svg"
                if before.get(sid) != xml.strip() or not svg.is_file():
                    export(index, svg)
                    print(f"exported {svg.name}")
    for problem in problems:
        print(f"FAIL: {problem}")
    print(f"{len(chinese)} of {len(titles)} scenarios drawn; " + ("OK" if not problems else f"{len(problems)} problem(s)"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
