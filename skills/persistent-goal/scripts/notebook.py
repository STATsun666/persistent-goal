"""Append Markdown notes, locate handoffs or compare evidence with saved snapshots.

Run from the project root, with one writer per notebook. No commands from
the notebook are executed. Unchanged bytes do not establish correctness.
"""
import argparse
import hashlib
import importlib.util
import json
from datetime import datetime
from pathlib import Path, PureWindowsPath
import re
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True

# Resolve our own copy even when a caller loads this file via importlib from
# a project directory that contains an unrelated md_view.py.
_spec = importlib.util.spec_from_file_location("md_view", Path(__file__).resolve().with_name("md_view.py"))
md = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(md)

PREFIX = "<!-- persistent-goal/v1 "
SUFFIX = " -->"
HEADING = re.compile(r"^ {0,3}#{1,6}[ \t]+")
HANDOFF = re.compile(r"交接|断点|接手|\b(?:handoff|checkpoint)\b", re.I)
NOTE = re.compile(r"^(?:\*\*(?:交接|断点|接手)\*\*|(?:交接|断点|接手)[：:])")
STAMP = re.compile(r"_\d{4}-\d\d-\d\dT[^_]+_")
PAGE_SIZE = 8


def project_file(raw):
    root = Path.cwd().resolve()
    win = PureWindowsPath(raw)
    if (not raw or win.drive or win.root or ".." in win.parts or ":" in raw
            or "\x00" in raw or raw.splitlines() != [raw]):
        raise ValueError(f"请使用项目内相对路径 {raw!r}")
    path = Path(raw.replace("\\", "/"))
    full = (root / path).resolve()
    if not full.is_relative_to(root) or full == root:
        raise ValueError(f"路径不在项目内 {raw!r}")
    return root / path


def digest(path):
    if not path.is_file():
        raise ValueError(f"找不到普通文件 {path.name}")
    h = hashlib.sha256()
    with path.open("rb") as f:
        for data in iter(lambda: f.read(1024 * 1024), b""):
            h.update(data)
    return h.hexdigest()


def one_line(value):
    if not isinstance(value, str):
        raise ValueError("请使用文字名称")
    value = value.strip()
    if not value or len(value.splitlines()) != 1:
        raise ValueError("标题和复核项名称需为一行非空文字")
    return value


def read_book(path):
    if path.suffix.lower() != ".md":
        raise ValueError("草稿需为 Markdown 文件（.md）")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("请使用普通草稿文件")
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def snapshots(text, markers=None):
    # A new snapshot replaces only its own check. Other checks stay live
    # even if they refer to the very same input.
    latest = {}
    lines = text.splitlines()
    for n, _ in md.scan(lines, require_closed=True):
        # Use the literal record. Inline Markdown must not rewrite JSON keys
        # or filenames, and quoted or inline examples are not registrations.
        line = lines[n - 1].strip()
        if not line.startswith("<!-- persistent-goal/"):
            continue
        try:
            if not line.startswith(PREFIX) or not line.endswith(SUFFIX):
                raise ValueError
            record = json.loads(line[len(PREFIX):-len(SUFFIX)])
            key = one_line(record["key"])
            files = record["files"]
            if not isinstance(files, dict) or not files:
                raise ValueError
            for raw, sha in files.items():
                project_file(raw)
                if not re.fullmatch("[0-9a-f]{64}", sha):
                    raise ValueError
            latest[key] = files
            if markers is not None:
                markers[key] = n
        except (KeyError, ValueError, TypeError, RecursionError) as err:
            raise ValueError(f"第 {n} 行的复核标记无法识别，需人工检查") from err
    return latest


def add(path, previous, args):
    # A closing fence in the new note must not silently repair an old one.
    md.assert_appendable(previous)
    title = one_line(args.title)
    text = (args.text if args.text is not None else sys.stdin.read()).strip()
    if not text or "<!-- persistent-goal/" in text:
        raise ValueError("请提供非空记录，不要在正文中加入复核标记")
    md.assert_appendable(text)
    if (args.key is None) != (args.watch is None):
        raise ValueError("--key 和 --watch 需一起提供")
    stamp = datetime.now().astimezone().isoformat(timespec="minutes")
    entry = [f"## {title}", "", f"_{stamp}_", "", text]
    if args.watch:
        key = one_line(args.key)
        files = {}
        for name in args.watch:
            target = project_file(name)
            if target.resolve() == path.resolve() or (path.exists() and target.samefile(path)):
                raise ValueError("不能将草稿自身作为核验依据")
            files[target.relative_to(Path.cwd().resolve()).as_posix()] = digest(target)
        record = json.dumps({"key": key, "files": files}, ensure_ascii=False)
        record = record.replace("--", r"\u002d\u002d").replace("<", r"\u003c").replace(">", r"\u003e")
        entry += ["", f"复核项 **{key}**　" + "、".join(files), PREFIX + record + SUFFIX]
    lead = "\n\n" if previous.strip() else "# 工作草稿\n\n"
    section = lead + "\n".join(entry) + "\n"
    # Check collected inputs before writing. Never rewrite older prose.
    snapshots(previous + section)
    path.parent.mkdir(exist_ok=True, parents=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(section)
    print(f"已追加 {title} → {args.book}")
    return 0


def clipped(text, size):
    return text if len(text) <= size else text[:size - 1] + "…"


def check(path, previous, brief=False, offset=None):
    if not path.is_file():
        raise ValueError("草稿不存在")
    markers = {}
    groups = snapshots(previous, markers)
    if not groups:
        print("没有可比对的文件记录。请直接核对工作草稿和现有材料。")
        return 2
    if offset is not None and (offset < 0 or not brief):
        raise ValueError("--offset 需与 --brief 一起使用，且不得为负数")
    offset = offset or 0
    failed = missing = 0
    page = []
    cache = {}
    for key, files in groups.items():
        for raw, expected in files.items():
            if raw not in cache:
                try:
                    cache[raw] = digest(project_file(raw))
                except (OSError, ValueError):
                    cache[raw] = None
            current = cache[raw]
            label = "无法读取" if current is None else "已改变" if current != expected else "未变"
            if not brief:
                print(f"{key} · {raw} · {label}")
            if current != expected:
                if brief and offset <= failed < offset + PAGE_SIZE:
                    page.append(f"行 {markers[key]} · {clipped(key, 38)} · {clipped(raw, 55)} · {label}")
                failed += 1
                missing += current is None
    if brief:
        if offset and offset >= failed:
            raise ValueError("已超出本次异常范围，请从 --offset 0 重新核查")
        # The page identifier includes the actual file states. The same
        # notebook may have a different set of exceptions between calls.
        version = hashlib.sha256(previous.encode("utf-8"))
        version.update(json.dumps(cache, sort_keys=True).encode("ascii"))
        print(f"核查版本 {version.hexdigest()[:16]} · {len(groups)} 项 · {len(cache)} 个路径"
              f" · 异常 {failed}（已改变 {failed - missing}，无法读取 {missing}）")
        if page:
            end = offset + len(page)
            print(f"异常 {offset + 1}–{end}/{failed}，长名称请按草稿行号回查。", *page, sep="\n")
            if end < failed:
                print(f"下一页改用 --brief --offset {end}。版本变化请从头查。")
        print("去掉 --brief 和 --offset 查看全部登记。未登记的材料另查。")
    print("只比对各项最近登记的文件内容。目标、口径和结论仍需复核。")
    return int(bool(failed))


def excerpt(label, rows, size):
    """Keep line numbers and both ends of a long range, especially late changes."""
    if not rows:
        return ""
    def take(source):
        left = size // 2
        result = []
        for n, line in source:
            item = f"{n} {line}"
            if len(item) + 2 > left:
                if left > 25:
                    result.append(clipped(item, left - 2))
                break
            result.append(item)
            left -= len(item) + 2
        return result

    if sum(len(str(n)) + len(line) + 3 for n, line in rows) <= size:
        shown = [f"{n} {line}" for n, line in rows]
    elif len(rows) == 1:
        n, line = rows[0]
        shown = [clipped(f"{n} {line}", size), "…本行截断，请回查原文…"]
    else:
        head = take(rows)
        tail = take(reversed(rows[len(head):]))
        shown = head + ["…摘录有截断，请回查原文…"] + tail[::-1]
    return "\n".join([f"【{label} · 行 {rows[0][0]}–{rows[-1][0]}】", *shown])


def resume(path, previous, hints=False):
    if not path.is_file() or not previous.strip():
        raise ValueError("草稿缺失或为空，请从最新要求和原件重建进度")
    groups = snapshots(previous)
    lines = previous.splitlines()
    rows = []
    start = after = opening_end = last_heading = None
    body_seen = False
    for n, visible in md.scan(lines):
        raw = lines[n - 1]
        if not visible.strip() or raw.lstrip().startswith("<!--") or STAMP.fullmatch(raw.strip()):
            continue
        heading = HEADING.match(raw)
        if heading:
            last_heading = len(rows)
            if body_seen and opening_end is None:
                opening_end = last_heading
        else:
            body_seen = True
        if (heading and HANDOFF.search(visible)) or NOTE.match(raw.strip()):
            start, after = len(rows), None
        elif heading and start is not None and after is None:
            after = len(rows)
        rows.append((n, raw))
    if not rows:
        raise ValueError("未找到可预览的正文，请直接回查草稿和原始记录")
    if hints:
        print("关键词不能判定授权或余额。按行号回查原文。")
        clues = md.hints(previous, limit=1160)
        if len(clues) + clues.count("\n") > 1160:
            # Keep complete lines. Rerunning selection with a smaller budget
            # can fit more short lines and increase CRLF overhead on Windows.
            while "\n" in clues and len(clues) + clues.count("\n") > 1140:
                clues = clues.rpartition("\n")[0]
            clues += "\n…超出上限，请回查全文。"
        print(clues)
        return 0
    print(f"草稿共 {len(lines)} 行，仅摘录旧记录。按本版行号补读原文，另查最新要求、项目规则和未登记材料。")
    if start is None:
        print("未定位到明确交接，请核对最新进度。")
        start = last_heading if opening_end is not None else len(rows)
        last_label = "末节"
    else:
        last_label = "最近交接"
    stop = min(opening_end, start) if opening_end is not None else start
    parts = [excerpt("开头", rows[:stop], 500 if after is not None else 800)]
    if stop < start:
        parts.append(f"另查未摘录的行 {rows[stop][0]}–{rows[start - 1][0]}。")
    parts.append(excerpt(last_label, rows[start:after], 800))
    if after is not None:
        parts.append(excerpt("交接后记录，注意更正", rows[after:], 600))
    print("\n".join(p for p in parts if p))
    print(f"已登记 {len(groups)} 项，尚未比对文件。请用 check BOOK --brief。" if groups
          else "无复核登记，请直接核对原件和实际流水。")
    print("跨节线索可用 resume BOOK --hints。旧记录不授权。行动前查清适用范围、撤销或更正、计费规则、实耗及是否已执行。")
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    writer = sub.add_parser("add", help="追加一条工作草稿")
    writer.add_argument("book")
    writer.add_argument("--title", required=True)
    writer.add_argument("--text", help="记录正文，省略时从标准输入读取")
    writer.add_argument("--key", help="本次重新核验的项目名")
    writer.add_argument("--watch", action="append", help="该项依据的相对文件路径，可多次指定")
    reader = sub.add_parser("resume", help="只读定位开头、最近交接和其后记录")
    reader.add_argument("book")
    reader.add_argument("--hints", action="store_true", help="改查全篇可能的约束、变更和用量线索")
    verify = sub.add_parser("check", help="检查之前核验过的文件是否改变")
    verify.add_argument("book")
    verify.add_argument("--brief", action="store_true", help="核验全部登记，只列统计和一页异常")
    verify.add_argument("--offset", type=int, help="配合 --brief，跳过前 N 条异常")
    args = p.parse_args()
    try:
        path = project_file(args.book)
        text = read_book(path)
        if args.action == "add":
            return add(path, text, args)
        if args.action == "resume":
            return resume(path, text, args.hints)
        return check(path, text, args.brief, args.offset)
    except (OSError, ValueError, RuntimeError) as exc:
        print(clipped(f"未能完成草稿操作，{exc}", 1100), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
