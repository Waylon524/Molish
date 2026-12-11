# 从未决目标到已核查的引理

[区室转运示例](../examples/author/proof-dialogue.mol)从 32 个分子开始。目标 `split33` 要求 B 区室至少有 17 个分子，同时 D 区室至少有 16 个。普通搜索在默认的 1,024 个状态内没能判定。下面用两条引理给出可独立复核的排除证明。

在仓库根目录或解压目录中执行。第一条命令会按约定以 3 退出，同时写入有效的 JSON。

```sh
bin/molish assist examples/author/proof-dialogue.mol split33 -o goal.json
```

`goal` 列出量词、条件和干预。`knownFacts` 只收录已通过的声明，并标明适用范围。`openObligations` 指明卡在哪里，例如尚未完成的归纳规则、未覆盖的初态或能改变结论的未知事实。也可以在源码中写 `#obligations split33`，或使用 `check --obligations split33 -o report.json` 查看同一目标。

## 提交证明

从 `proposalTemplate` 复制协议、模型摘要、目标名和查询摘要，只填入希望核查的声明。

```sh
python3 - <<'PY'
import json
from pathlib import Path
goal = json.loads(Path("goal.json").read_text())
proposal = goal["proposalTemplate"]
proposal["declarations"] = [
    "invariant conserved = NA + NB + NC + ND == 32",
    "lemma bound = NB + ND <= 32 by linear using conserved"
]
Path("proposal.json").write_text(json.dumps(proposal))
PY
bin/molish assist examples/author/proof-dialogue.mol split33 --proposal proposal.json -o answer.json
```

预期 `accepted` 为真，`previousStatus` 为 `UNKNOWN`，`status` 为 `NO`。先检查每个转运事件是否保持总量，再从总量和非负性推出 B 与 D 合计至多为 32。目标要求两者合计至少为 33。`usedPremises` 列出实际使用的引理，`submissions` 保存各自的证书。也可直接运行 `bin/molish check examples/author/proof-dialogue.mol --discover conservation`，让求解器寻找可用的守恒律。

## 信任范围

- `assist` 每次从源文件开始。它不会修改源文件或保存会话。要延续一轮推理，下一份提案需包含所有希望继续使用的声明。
- 提案限具体模型的当前状态可达性查询。可以一次提交 1 到 32 行 `invariant`、`always`、`never`、`theorem` 或 `lemma` 声明，每行至多 8,192 个字符。其他目标可查看义务和结果。开放关系中的未知事实不能通过提案直接设为真。
- 每条声明都要独立通过核查。任何一条失败或未决，整批都不会进入原目标的证明上下文。即使全部通过，也可能仍无法解决目标。查询摘要绑定原始问题和预算，过期提案会被拒绝。
- 退出码 0 表示有确定结论，1 表示声明未获接纳或要求失败，2 表示输入错误，3 表示尚未判定或覆盖不全。可达性查询的 `NO` 是确定结论。
- 对普通查询，按[离线核查说明](verification.md)提取顶层 `modelCbor` 和 `answer` 中的 `queryCbor`、`resultCbor`。复核时应使用自己信任的模型及问题字节。`assist` 输出是对话数据，完整报告复现使用 `check -o` 与 `verify --source`。
