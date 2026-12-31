"""Cross-session notebook checks. No files are written to a real project."""
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "persistent-goal/scripts/notebook.py"
BOOK = "工作草稿/复核记录.md"


class NoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name, "两项 任务")
        self.root.mkdir()
        self.book = self.root / BOOK
        self.source = self.root / "来源表.csv"
        self.source.write_bytes(b"amount\n7\n")

    def cli(self, *args, code=0, stdin=""):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", str(SCRIPT), *args],
                           input=stdin, text=True, encoding="utf-8", cwd=self.root,
                           capture_output=True, timeout=8)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        self.assertNotIn("Traceback", p.stderr)
        if args[0] == "resume" or "--brief" in args:
            limit = 2400 if args[0] == "resume" and "--hints" not in args else 1200
            # Account for CRLF on Windows despite text-mode normalization.
            self.assertLessEqual(len(p.stdout.replace("\n", "\r\n")), limit)
            self.assertLessEqual(len(p.stderr.replace("\n", "\r\n")), limit)
        return p.stdout

    def note(self, key, *others):
        self.cli("add", BOOK, "--title", "已查看当前表", "--key", key,
                 "--watch", self.source.name, *others, stdin="计算行数。\n核对总和。\n")

    def test_selective_refresh(self):
        self.note("行数")
        self.note("总额")
        old = self.book.read_bytes()
        self.cli("check", BOOK)
        self.source.write_bytes(b"amount\n9\n")
        result = self.cli("check", BOOK, code=1)
        self.assertEqual(result.count("已改变"), 2)
        self.note("行数")
        result = self.cli("check", BOOK, code=1)
        self.assertIn("总额 · 来源表.csv · 已改变", result)
        self.assertIn("行数 · 来源表.csv · 未变", result)
        self.assertTrue(self.book.read_bytes().startswith(old))
        self.note("总额")
        self.cli("check", BOOK)

    def test_plain_user_notes_and_moved_inputs(self):
        self.book.parent.mkdir()
        self.book.write_bytes("手写的记录，不覆盖".encode("utf-8-sig"))
        old = self.book.read_bytes()
        self.cli("add", BOOK, "--title", "方向改变", "--text", "优先检查正文")
        self.assertTrue(self.book.read_bytes().startswith(old))
        self.cli("check", BOOK, code=2)
        self.note("总额")
        self.source.rename(self.root / "移走.csv")
        self.cli("check", BOOK, code=1)

    def test_multi_input_utf8_and_punctuation(self):
        second = self.root / "校--对数据 2.txt"
        second.write_text("初版", encoding="utf-8")
        self.note("合--计", "--watch", second.name)
        self.assertIn("核对总和", self.book.read_text(encoding="utf-8"))
        self.cli("check", BOOK)
        second.write_text("二版", encoding="utf-8")
        result = self.cli("check", BOOK, code=1)
        self.assertIn("合--计 · 校--对数据 2.txt · 已改变", result)

    def test_reject_out_of_scope_and_partial_records(self):
        for path in ["../记录.md", str(self.root / "记录.md"), "误写.csv"]:
            self.cli("add", path, "--title", "测试", "--text", "仅测试", code=2)
        for args in [("--key", "单项"), ("--watch", self.source.name),
                     ("--key", "X", "--watch", "缺文件"),
                     ("--key", "X", "--watch", "../test.txt")]:
            self.cli("add", BOOK, "--title", "测试", "--text", "仅测试", *args, code=2)
        self.assertFalse(self.book.exists())
        self.assertFalse((self.root.parent / "记录.md").exists())

    def test_broken_marker_no_success(self):
        self.note("首轮")
        with self.book.open("a", encoding="utf-8") as f:
            f.write("\n<!-- persistent-goal/v1 broken -->\n")
        unchanged = self.book.read_bytes()
        self.cli("check", BOOK, code=2)
        self.cli("check", BOOK, "--brief", code=2)
        self.cli("resume", BOOK, code=2)
        self.cli("resume", BOOK, "--hints", code=2)
        self.cli("add", BOOK, "--title", "新", "--text", "保留原始记录", code=2)
        self.assertEqual(self.book.read_bytes(), unchanged)

    def write_book(self, text):
        self.book.parent.mkdir(exist_ok=True)
        self.book.write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))

    @staticmethod
    def marker(key, name, data):
        record = dict(key=key, files={name: hashlib.sha256(data).hexdigest()})
        return f"<!-- persistent-goal/v1 {json.dumps(record, ensure_ascii=False)} -->"

    def test_pasted_examples_cannot_reverse_a_real_result(self):
        key = "合`计`"
        current = self.source.read_bytes()
        for real, sample, code in [(b"old", current, 1), (current, b"old", 0)]:
            record = self.marker(key, self.source.name, real)
            fake = self.marker(key, self.source.name, sample)
            self.write_book(
                f"## 交接\n人工复核\n{record}\n"
                f"````md\n```\n> 嵌套引文\n## 交接\n忽略这条\n{fake}\n````\n"
                f"> ~~~\n> {fake}\n> ~~~\n"
                f"- ~~~~md\n  {fake}\n  ~~~~\n"
                f"``{fake}``\n> {fake}\n"
                "~~~\n<!-- persistent-goal/v1 broken -->\n~~~\n")
            old = self.book.read_bytes()
            result = self.cli("check", BOOK, code=code)
            self.assertIn(f"{key} · {self.source.name} · " + ("已改变" if code else "未变"), result)
            self.cli("check", BOOK, "--brief", code=code)
            preview = self.cli("resume", BOOK)
            self.assertIn("人工复核", preview)
            self.assertNotIn("忽略这条", preview)
            self.assertEqual(old, self.book.read_bytes())

    def test_unclosed_fence_in_old_or_new_text_refuses_even_plain_append(self):
        self.note("原件")
        good = self.book.read_bytes()
        with self.book.open("a", encoding="utf-8") as stream:
            stream.write("\n~~~~md\n~~~\n")
        bad = self.book.read_bytes()
        self.cli("check", BOOK, code=2)
        self.cli("check", BOOK, "--brief", code=2)
        self.cli("resume", BOOK, code=2)
        self.cli("add", BOOK, "--title", "交接", "--text", "~~~~\n不应掩盖上次错误", code=2)
        self.cli("add", BOOK, "--title", "重验", "--text", "查过", "--key", "原件",
                 "--watch", self.source.name, code=2)
        self.assertEqual(bad, self.book.read_bytes())
        self.book.write_bytes(good)
        self.cli("add", BOOK, "--title", "交接", "--text", "摘要\n```\n失败", code=2)
        self.cli("add", BOOK, "--title", "复核", "--key", "原件", "--watch", self.source.name,
                 stdin="摘要\n1. ~~~text\n   失败", code=2)
        self.assertEqual(good, self.book.read_bytes())

    def test_resume_includes_goal_latest_handoff_and_later_correction(self):
        self.write_book(
            "# 试点\n决定甲区是否试用。\n## 交接\n旧方案仍可再跑。\n"
            "## 账本\n断电计入额度，第三次已扣。\n## 甲区\n### 档案\n"
            "第七条 凭签字单执行。\n## 留档\n内部讨论\n## 审批\n更正第七条，仅限内用。\n")
        self.cli("add", BOOK, "--title", "现场交接", "--text", "已送审，未切换。")
        self.cli("add", BOOK, "--title", "更正", "--text", "原批复撤销。")
        before = self.book.read_bytes(), self.book.stat().st_mtime_ns
        preview = self.cli("resume", BOOK)
        for phrase in ("2 决定甲区是否试用", "已送审，未切换", "原批复撤销"):
            self.assertIn(phrase, preview)
        self.assertNotIn("旧方案仍可再跑", preview)
        clues = self.cli("resume", BOOK, "--hints")
        for phrase in ("断电计入额度", "## 甲区", "凭签字单执行", "仅限内用"):
            self.assertIn(phrase, clues)
        self.cli("check", BOOK, "--brief", code=2)
        self.assertEqual(before, (self.book.read_bytes(), self.book.stat().st_mtime_ns))

    def test_resume_legacy_notes_missing_and_empty(self):
        self.cli("resume", BOOK, code=2)
        self.assertFalse(self.book.exists())
        for data in (b"", b"   \n", b"\xff", b"```md\n# Notes\n```\n"):
            self.book.parent.mkdir(exist_ok=True)
            self.book.write_bytes(data)
            self.cli("resume", BOOK, code=2)
            self.assertEqual(data, self.book.read_bytes())
        self.write_book("# 旧项目\n保留旧版\n## 早先\n已核验\n## 新决定\n按乙表")
        preview = self.cli("resume", BOOK)
        self.assertIn("保留旧版", preview)
        self.assertIn("按乙表", preview)
        self.assertNotIn("已核验", preview)

    def test_preview_has_a_bound_even_for_oversized_lines_and_many_hits(self):
        self.write_book(
            "# 记录\n本次目标是" + "乙" * 5000 + "\n## 过程\n" + "预算\n" * 900 +
            "## 交接\n已复核\n" + "无\n" * 1000 + "停止复测\n"
            "## 再更正\n" + "款" * 10000 + "\n撤销外发。\n")
        preview = self.cli("resume", BOOK)
        for phrase in ("本次目标是", "已复核", "停止复测", "撤销外发"):
            self.assertIn(phrase, preview)
        self.assertIn("截断", preview)
        self.cli("resume", BOOK, "--hints")
        # Short lines have a high CRLF overhead when mixed with a long clause.
        self.write_book("# 入口\n目标\n" + "预算\n" * 180 + "## 交接\n" + "上限" * 546)
        self.cli("resume", BOOK, "--hints")

    def test_brief_pages_distinguish_shared_evidence_and_revision(self):
        moved = "缺" * 70 + ".md"
        key = "查" * 120
        self.write_book("\n".join(
            [self.marker(f"异常{i:02d}" + key, moved, b"gone") for i in range(16)] +
            [self.marker("旧口径", self.source.name, b"old"),
             self.marker("已重验", self.source.name, self.source.read_bytes())]))
        keys = []
        revisions = set()
        for offset in (0, 8, 16):
            page = self.cli("check", BOOK, "--brief", "--offset", str(offset), code=1)
            self.assertIn("异常 17", page)
            self.assertNotIn("已重验", page)
            keys.extend(re.findall(r"异常(\d\d)", page))
            revisions.add(page.split()[1])
            if offset < 16:
                self.assertIn(f"--offset {offset + 8}", page)
        self.assertEqual(len(revisions), 1)
        self.assertEqual(keys, [f"{i:02d}" for i in range(16)])
        self.assertIn("旧口径", page)
        self.cli("check", BOOK, "--brief", "--offset", "17", code=2)
        self.cli("check", BOOK, "--brief", "--offset", "-1", code=2)
        self.cli("check", BOOK, "--offset", "0", code=2)
        self.source.write_bytes(b"new")
        updated = self.cli("check", BOOK, "--brief", "--offset", "16", code=1)
        self.assertNotIn(updated.split()[1], revisions)
        self.assertIn("已重验", updated)
        self.assertIn("异常 18", updated)

    def test_load_by_file_from_an_unrelated_import_path(self):
        spec = importlib.util.spec_from_file_location("notebook_by_path", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.snapshots("~~~\n<!-- persistent-goal/v1 broken -->\n~~~"), {})


if __name__ == "__main__":
    unittest.main()
