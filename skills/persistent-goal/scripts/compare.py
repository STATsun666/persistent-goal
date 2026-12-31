"""只读复核一行一方案的实验 CSV。退出 0 表示计算成功，达标和预算分开报告。"""
import argparse
import csv
import json
import operator
import re
import sys
from decimal import Decimal, InvalidOperation


OPS = {">=": operator.ge, "<=": operator.le, ">": operator.gt,
       "<": operator.lt, "==": operator.eq}


def number(raw, label):
    value = raw.strip()
    if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?", value):
        try:
            return Decimal(value)
        except InvalidOperation:
            pass
    raise ValueError(f"{label} 需要有限数值，实际为 {raw!r}")


def requirement(text):
    match = re.fullmatch(r"([^<>=!]+)(>=|<=|==|>|<)(.+)", text)
    if not match:
        raise ValueError(f"无法解析约束 {text!r}，例如 hits>=95")
    column, op, threshold = match.groups()
    return column.strip(), op, number(threshold, text)


def compare(reader, args):
    names = [s.strip() for s in next(reader, [])]
    if not names or "" in names or len(set(names)) != len(names):
        raise ValueError("需要非空、无重名的 CSV 表头")
    minimize = args.minimize is not None
    metric = args.minimize if minimize else args.maximize
    target = None if args.target is None else number(args.target, "--target")
    rules = [requirement(r) for r in args.require]
    numbers = {metric, *(name for name, _, _ in rules)}
    required = {args.id, *numbers, *args.same}
    if args.id in numbers:
        raise ValueError("方案标识列不能用作数值指标")
    if args.success is not None:
        status, sep, success = (s.strip() for s in args.success.partition("="))
        if not sep or not success or "=" in success or status in numbers or status == args.id:
            raise ValueError("--success 需要独立的状态列及成功值，例如 status=ok")
        required.add(status)
    if required.difference(names):
        raise ValueError(f"缺少列 {sorted(required.difference(names))}")

    seen, fixed, feasible, results = set(), {}, {}, []
    for fields in reader:
        line = f"第 {reader.line_num} 行"
        if len(fields) != len(names):
            raise ValueError(f"{line} 列数与表头不同")
        row = dict(zip(names, (v.strip() for v in fields)))
        key = row[args.id]
        if not key or key in seen:
            raise ValueError(f"{line} 方案名缺失或重复 {key!r}，每个方案只能有一行")
        seen.add(key)
        for name in args.same:
            if not row[name] or fixed.setdefault(name, row[name]) != row[name]:
                raise ValueError(f"{line} 的 {name} 为空或口径不一致")
        if args.success is not None:
            if not row[status]:
                raise ValueError(f"{line} 的 {status} 为空")
            if row[status] != success:
                results.append({"方案": key, "状态": "失败", "原因": [f"{status}={row[status]}"]})
                continue
        values = {n: number(row[n], f"{line} {n}") for n in numbers}
        reasons = [f"{name}={values[name]} 不满足 {op}{cut}"
                   for name, op, cut in rules if not OPS[op](values[name], cut)]
        if not reasons:
            feasible[key] = values[metric]
        results.append({"方案": key, "指标值": values[metric], "原因": reasons,
                        "状态": "不合格" if reasons else "可行"})

    best = (min if minimize else max)(feasible.values(), default=None)
    winners = [name for name, value in feasible.items() if value == best]
    for item in results:
        if item["状态"] == "可行":
            if item["指标值"] == best:
                item["状态"] = "最优"
            else:
                item["原因"].append(f"{metric} 未达到可行最优值 {best}")
    achieved = None if target is None else (
        best is not None and (best <= target if minimize else best >= target))
    budget = None
    if args.limit is not None:
        used = len(results) - args.prior
        if used < 0:
            raise ValueError("--prior 大于当前数据行数，请检查日志是否完整")
        budget = {"上限": args.limit, "原有行": args.prior, "已用": used,
                  "剩余": max(0, args.limit - used), "超限": max(0, used - args.limit)}
    return {"指标": metric, "方向": "最小" if minimize else "最大", "固定列": fixed,
            "约束": args.require, "成功条件": args.success,
            "最优方案": winners, "最优值": best, "目标": target, "目标达成": achieved,
            "可行数": len(feasible), "预算": budget, "逐项结果": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("csv", help="UTF-8 CSV 文件")
    parser.add_argument("--id", required=True, help="唯一方案名所在列")
    direction = parser.add_mutually_exclusive_group(required=True)
    direction.add_argument("--minimize", help="越小越好的指标列")
    direction.add_argument("--maximize", help="越大越好的指标列")
    parser.add_argument("--require", action="append", default=[], help="可重复，如 'hits>=95'")
    parser.add_argument("--same", action="append", default=[], help="必须一致的列，如 suite，可重复")
    parser.add_argument("--success", help="仅指定状态参与比较，如 status=ok。失败也计入预算")
    parser.add_argument("--target", help="主指标目标值，允许相等")
    parser.add_argument("--limit", type=int, help="本次可新增的数据行数")
    parser.add_argument("--prior", type=int, help="本次预算开始前的数据行数")
    args = parser.parse_args()
    if (args.limit is None) != (args.prior is None) or min(args.limit or 0, args.prior or 0) < 0:
        parser.error("--limit 与 --prior 必须成对使用，均为非负整数")
    try:
        with open(args.csv, encoding="utf-8-sig", newline="") as source:
            summary = compare(csv.reader(source, strict=True), args)
        print(json.dumps(summary, ensure_ascii=False, default=str, indent=2))
    except (ValueError, csv.Error, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
