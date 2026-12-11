# 用已核查的结论回答新问题

[四区室模型](../examples/author/transfer-proofs.mol)中有 32 个分子，初态都在 A 区。每次转运只移动 1 个分子。B 区需要至少 17 个分子，D 区还能接收多少？

```mol
invariant conserved = NA + NB + NC + ND == 32
lemma upper_bound = NB + ND <= 32 by linear using conserved

possible split33 = NB >= 17 & ND >= 16
possible split32 = NB >= 17 & ND >= 15
```

在 Molish 根目录执行以下命令。

```sh
bin/molish check examples/author/transfer-proofs.mol --dependencies split33 -o transfer.json
bin/molish verify transfer.json --source examples/author/transfer-proofs.mol --check-options --dependencies split33
```

| 声明 | 结果 | 检查依据 |
| --- | --- | --- |
| `conserved` | PASS | 初态总数为 32，每条转运规则的净变化为 0 |
| `upper_bound` | PASS | 从总数中扣除非负的 NA 和 NC，余量至多为 32 |
| `split33` | NO | 目标要求 NB + ND 至少为 33，与上限矛盾 |
| `split32` | YES | 先把 15 个分子逐一送至 D，再把 17 个分子送至 B，共 62 步 |

删除 `lemma` 行，求解器也可以直接使用 `conserved` 排除 `split33`。算术相容仍需实际轨迹才能证明可达。在单源、每步搬运 1 个分子的转运图中，求解器可按有向最短路构造满足多个区室下限的轨迹。额外的状态变化、一般反应计量或多源库存会使该策略退回常规搜索。

## 哪些结论可以复用

1. `theorem` 先按规则结构进行[符号归纳](induction.md)。通过核查后，按每个具体初态代入 `initial(E)`。超出封包常量范围的代入结果不会用于组合。
2. `invariant`、`always`、`never` 和 `lemma` 按声明顺序检查。只有对所有初态都通过的无参数单个计数等式或不等式可以加入证明上下文。支持守恒、显式闭包和组合证书。分组不变量、未决结论、反例以及 `expect` 都不会提供前提。
3. `by linear using a, b` 只在列出的已证结论中选择直接前提，保留它们的传递依赖。名称必须先声明。若其他方法找到了反例，报告为 FAIL。若只能用其他方法证明性质，报告保留独立结果，指定推导仍为 UNKNOWN。
4. 普通状态查询可以自动组合已核查的前提。前提来自无干预模型，在只减少可用转移的干预下仍成立。时序目标和全路径查询沿用各自的证明系统。

每次查询重新核查所需的前提和算术步骤。不同初态的数值不能互换。删除、替换或改写模型中的规则后，原结果的模型摘要失效。

## 读取证明

`queries.split33.derivation` 记录依赖名称、规则、涉及的初始计数、矛盾所用的目标条件和按顺序排列的证明步骤。多个初态时，使用 `cases` 读取逐案证明。原始证书仅依赖机器模型和查询，作者名称由报告映射。完整 JSON 报告还绑定源文件、模块和构建摘要。

组合核查只需要整数运算。发现过程有界，不能保证找出所有成立的线性推论。未找到组合时继续普通搜索。使用 `--closure-only` 可以比较基线搜索，它跳过组合和直接构造策略，按独立可达性检查各条性质，不要求匹配作者指定的线性证明方法。独立的 `theorem` 声明仍会核查。

[二进制核查步骤](verification.md) · [证明格式](../engine/Molish-v1.0-spec.md#组合线性证明) · [依赖与证据](dependencies.md)
