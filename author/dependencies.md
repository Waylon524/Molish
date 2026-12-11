# 追踪证明依赖和科学证据

用[复合体组装模型](../examples/author/assembly-context.mol)检查亚基从 C1 转入 C2 的过程。示例里的来源是虚构的测试记录。

```sh
python3 engine/molish.py check examples/author/assembly-context.mol \
  --dependencies transfer --assumptions transfer --evidence transfer -o transfer.json
```

也可以在模型中直接写入需要显示的视图。

```mol
#dependencies transfer
#assumptions transfer
#evidence transfer
```

`transfer` 的见证先释放 Alpha，再把它招募到 C2。招募要读取静态事实 `compatible(Alpha, C2)`。中性条件下，Notes 支持这个事实并将它列为假设。酸性条件下，Review 反对它。两种初态都能得到合法的见证。来源的立场会改变证据报告，规则是否可执行仍由模型中的条件决定。

## 三个视图

- `--dependencies` 展示核查使用的证明。轨迹列出有序的实际事件、初态条件和静态条件。不可达证书按种类列出所依赖的前提、结构约束、受阻的写入或检查过的规则。组合推理保留已证前提和推导步骤。归纳证明列出核查过的规则及守卫索引，其形式结论适用于任意合法初始计数。证据适用范围仍按声明的初态分别显示。
- `--assumptions` 列出仅由作者声明的前提，以及明确标为假设的支持记录。反对和提及不算作支持。有文献或观测支持的前提仍可能依赖另一项明确的假设，两者会同时保留。没有记录不表示已经得到实验证实。
- `--evidence` 按每个初态的只读上下文筛选来源，保留支持、反对和提及的原始立场。来源别名指向 JSON 的 `sources`，断言编号指向 `claims`。证据报告不自行核实文献内容。

JSON 的 `dependencies` 按声明名索引，每项的 `cases` 用 `caseId` 与原始报告对应。`proof` 保存形式依赖，`assumptions` 和 `evidence` 保存科学归因。见证中的 `sinceStep` 指条件从何时开始持续为真，0 代表初态。对计数比较，这不意味着每一个计数值都一直没有变化。不变量用 `PASS`、`FAIL`、`UNKNOWN` 报告性质本身，`violationVerdict` 单独保存违反该性质能否发生。预算不足或没有覆盖的初态不继承其他初态的证明。对由多个条件组成的不变量，`parts` 分别保留各个违反条件的结果和证书依据。

`evidenceScope` 说明本次可追溯到什么程度。

| 范围 | 证据覆盖 |
| --- | --- |
| `trace-premises` | 轨迹中的规则、正向静态事实、从初态一直成立的关系事实以及绑定到的具名实体和条件中直接引用的实体。历史筛选条件与聚合成员计数保留形式依据，不逐项推断科学来源 |
| `checked-rule-schemas` | 证明涉及的规则声明，例如检查守恒时覆盖的所有规则。闭包或全路径排名不会额外枚举每个状态下的事实引用 |
| `structural` | 证明依据为结构约束或没有允许的写入者，不据此推断某项科学证据缺失 |

## 判断规则能否替代

一条轨迹用了哪些规则，与达到同一目标需要哪些规则是两个问题。可对[通道模型](../examples/author/channel-gating.mol)同时请求干预分析。

```sh
python3 engine/molish.py check examples/author/channel-gating.mol \
  --dependencies transported \
  --minimal-supports transported open_by_signal open_by_voltage \
  --minimal-blocks transported open_by_signal open_by_voltage -o gate.json
```

记录的见证使用信号开门。保留其余背景规则时，单独保留电压开门也能通行。要在这组候选规则里阻断通行，必须同时禁用两条开门规则。

`mechanismAnalyses` 保留每组候选规则、已证明的集合和搜索完成情况。最小支持集的结论限于对应初态、目标绑定及背景规则，最小阻断集沿用原查询的初态量词。单独禁用后就能把原查询从 YES 改为 NO 的候选规则列在 `individuallyNecessary` 中。完整证书在报告的 `minimalSupports` 或 `minimalBlocks` 对应索引下。搜索未完成时，已找到的集合仍有依据，不能推断已经列全。
