"""Black-box tests for the optional read-only comparison helper."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "persistent-goal" / "scripts" / "compare.py"


class CompareTests(unittest.TestCase):
    def invoke(self, data, *args, valid=True):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp, "方案 1.csv")
            original = data.encode("utf-8-sig")
            file.write_bytes(original)
            p = subprocess.run([sys.executable, "-B", str(SCRIPT), str(file), "--id", "方案", *args],
                               cwd=tmp, encoding="utf-8", capture_output=True, timeout=10)
            self.assertEqual(list(Path(tmp).iterdir()), [file])
            self.assertEqual(file.read_bytes(), original)
            self.assertEqual(p.returncode, 0 if valid else 2, p.stderr or p.stdout)
            if valid:
                return json.loads(p.stdout)
            self.assertFalse(p.stdout)
            self.assertNotIn("Traceback", p.stderr)

    def test_failures_count_but_cannot_win(self):
        result = self.invoke(
            "集,方案,status,ms,hits\nM7,原,ok,450,99\nM7,快,ok,248,91\nM7,中,ok,322,97\nM7,宽,err,,\n",
            "--minimize", "ms", "--require", "hits>=95", "--same", "集", "--success", "status=ok",
            "--target", "300", "--limit", "3", "--prior", "1")
        self.assertEqual(result["最优方案"], ["中"])
        self.assertFalse(result["目标达成"])
        self.assertEqual((result["预算"]["已用"], result["预算"]["剩余"], result["预算"]["超限"]), (3, 0, 0))
        self.assertEqual([x["状态"] for x in result["逐项结果"]], ["可行", "不合格", "最优", "失败"])
        self.assertTrue(all(x["原因"] for x in result["逐项结果"] if x["状态"] != "最优"))

    def test_ties_and_excess_independent_of_target(self):
        result = self.invoke(
            '方案,分,用时\n"甲,一",0.90,12\n乙,9e-1,15\n丙,1,16\n丁,0.899999999999999999,13\n',
            "--maximize", "分", "--require", "用时<=15", "--require", "用时 > 10",
            "--target", "0.9", "--prior", "0", "--limit", "3")
        self.assertTrue(result["目标达成"])
        self.assertEqual(result["最优方案"], ["甲,一", "乙"])
        self.assertEqual(result["预算"]["超限"], 1)

    def test_no_feasible_solution(self):
        result = self.invoke("方案,ms,valid\nA,1,0\n", "--minimize", "ms",
                             "--require", "valid==1", "--target", "2")
        self.assertEqual(result["最优方案"], [])
        self.assertIsNone(result["最优值"])
        self.assertFalse(result["目标达成"])
        self.assertIsNone(result["预算"])

    def test_no_implicit_limits(self):
        result = self.invoke("方案,ms\nA,120\nB,119\n", "--minimize", "ms", "--require", "ms<120")
        self.assertIsNone(result["目标达成"])
        self.assertIsNone(result["预算"])
        self.assertEqual(result["可行数"], 1)

    def test_ambiguous_data(self):
        for data, extra in [
            ("方案,ms, ms\nA,2,4\n", []), ("方案,ms\nA,2\n A ,3\n", []),
            ("方案,ms\n,2\n", []), ("方案,ms\nA\n", []), ("方案,ms\nA,2,3\n", []),
            ("方案,ms\nA,NaN\n", []), ("方案,ms\nA,inf\n", []),
            ("方案,ms\nA,1_00\n", []), ("方案,ms\nA,120ms\n", []),
            ("方案,ms,state\nA,,err\n", []),
            ("方案,ms,state\nA,1,\n", ["--success", "state=ok"]),
            ("方案,ms,state\nA,,ok\n", ["--success", "state=ok"]),
            ("方案,ms,集\nA,1,M1\nB,2,M2\n", ["--same", "集"]),
        ]:
            with self.subTest(data=data):
                self.invoke(data, "--minimize", "ms", *extra, valid=False)

    def test_invalid_parameters(self):
        for extra in [
            ["--limit", "3"], ["--prior", "0"], ["--limit", "-1", "--prior", "1"],
            ["--limit", "3", "--prior", "2"], ["--target", "NaN"], ["--require", "ms=1"],
            ["--require", "ms>=2 or ms<3"], ["--require", "other>0"], ["--maximize", "ms"],
        ]:
            with self.subTest(args=extra):
                self.invoke("方案,ms\nA,1\n", "--minimize", "ms", *extra, valid=False)


if __name__ == "__main__":
    unittest.main()
