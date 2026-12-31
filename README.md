# Persistent Goal

**把一项跨会话的任务推进到可以验收。** 用户决定目标与边界，代理沿用项目证据选路、试验、核验，交接时说明已做和未做的事。

2.2 · [技能入口](skills/persistent-goal/SKILL.md) · [离线目标生成器](目标生成器.html) · [接续指南](skills/persistent-goal/references/resume.md) · [MIT](LICENSE)

## 从一句话开始

```text
$persistent-goal 接着导览卡试印，核清剩余次数，按最新批复给我下批安排。
把依据和仍待确认的事情记在原草稿里，不要实际印制或对外发送。
```

也可以说「只拟目标，本轮只读」。想一步步组织任务时，把仓库下载到本机，直接打开 [目标生成器](目标生成器.html) 填写并复制提示词。网页离线运行，刷新前请先复制需要保留的文字。

## 安装

把 [skills/persistent-goal](skills/persistent-goal/) 整个目录复制到目标项目的 `.agents/skills/` 下。个人安装可复制到 `~/.codex/skills/`。若设置了 `CODEX_HOME`，个人目录位于其下的 `skills/`。升级前比对并备份已有同名目录。选择一个范围即可。

确认目标路径是 `.agents/skills/persistent-goal/SKILL.md` 或个人目录下的对应文件。从目标项目根开启新会话，用 `$persistent-goal` 点名。技能本身不会启动后台任务、改变运行权限或替你开启宿主持久模式。

## 怎样恢复一个旧项目

1. 先看当前委托、项目约定、已有报告与目标草稿。遇到旧结论，找到当时的依据和后续更正。
2. 对照实际记录核算余量。中断的提交、付费操作等先查是否已生效。缺一项依据时，只暂停依赖那一项的操作。
3. 在重要阶段保留足以复核的[工作草稿](skills/persistent-goal/references/notebook.md)。已有实验本就继续用它。项目未指定时，可在允许写入的范围内使用 `工作草稿/<主题>.md`。
4. 需要长期维护项目结论时可配合独立的 `project-insight`，明确说「同时维护项目洞见」。日常执行不要求安装另一技能。

## 试一次有陷阱的交接

[试印示例](examples/pilot/)里，草稿说还有一批试印额度。查看[原始流水](examples/pilot/evidence/print.csv)和计次规则，第一次卡纸报废也计入了三批上限。示例均为虚构。可以复制目录试用，再对照[复核后的交接](examples/reviewed/notes.md)。

下列只读命令在仓库根运行，使用 Python 3.9+ 标准库。手写 Markdown 不依赖 Python。

```sh
cd examples/pilot
python -B -X utf8 ../../skills/persistent-goal/scripts/notebook.py resume notes.md
python -B -X utf8 ../../skills/persistent-goal/scripts/notebook.py resume notes.md --hints
python -B -X utf8 ../../skills/persistent-goal/scripts/notebook.py check notes.md --brief
```

`resume` 定位开头、最近交接和后续补记。`--hints` 查询全文的边界和用量线索。`check` 核对已登记文件，退出码 0 只代表内容相符，1 表示有变化或无法读取，2 表示无记录或无法核验。示例中原表未变，[新决定](examples/pilot/evidence/decision.md)仍会改变选项。

## 开发与测试

从仓库根运行 `python -B -X utf8 -m unittest discover -s tests -v`。可选的网页测试 `node tests/test_generator.cjs` 还需本机 Chrome 和可解析的 Playwright。提交问题时请用虚构或脱敏输入，并注明 Python 版本、应有结果和实际结果。

## English quick start

Persistent Goal helps an agent resume work from project evidence, verify what was already done, and stop at a testable result. Copy [skills/persistent-goal](skills/persistent-goal/) into your project's `.agents/skills/` or your personal Codex skills directory. Start a new session and try:

```text
$persistent-goal Resume this pilot. Reconcile failed attempts against the budget,
check the latest decision, and write a recommendation. Do not place an order.
```

Use the offline prompt builder or plain text. Optional local tools require Python 3.9+ and use only the standard library. The skill cannot recover instructions that were never recorded or guarantee what a host keeps after context compression.
