# 谓词、模块与性质声明

## 复用条件

[受体示例](../examples/author/predicates.mol)将识别、配体在场和受体静息合并为一个有类型的谓词。同一组条件可以用于规则、查询和不变量。

```mol
predicate available(r: Receptor, l: Ligand) =
    recognizes(r, l)
    & is(Availability, l, present)
    & is(Activity, r, resting)

rule activate(r: Receptor, l: Ligand)
    when available(r, l)
    -> set(Activity, r, active)

query candidates(r: Receptor, l: Ligand) = available(r, l)
invariant no_wrong_pair = not (available(R2, L1))
```

谓词声明和每次调用都会检查参数类型。可以引用先前声明的谓词，不能递归或写入状态。没有参数时写 `predicate ready() = ...` 并用 `ready()` 调用。谓词在编译时按类型化变量展开，枚举值和字段名保持原义。用于成员计数时，展开后的每个条件都必须是涉及该成员的关系或分组状态测试。

将声明分行时，后续行缩进并放在 `=`、`->` 或 `&` 之后，也可用 `when`、`&`、`->`、`without` 或 `by` 等引导续行。诊断标明声明的起始行。

## 导入本地模块

将上述谓词保存到主模型旁的 [molecular/binding.mol](../examples/author/molecular/binding.mol)，再在模型中用 `import molecular.binding` 代替谓词声明。导入位置必须在所需的类型、关系和状态声明之后。

模块名以点分隔，始终相对主模型所在目录解析。模块可包含谓词、模板和其他导入。重名、循环、越出目录的路径和第 65 层嵌套都会报错。同一个文件多次导入只处理一次。研究报告在 `inputs.model.imports` 中记录每个模块实际读取的文件及其 SHA-256。分享模型时保留这些相对路径。

## 区分可达、必达与不变量

在[通道模型](../examples/author/path-properties.mol)中，通道可以反复打开或关闭。禁止关闭后，每条极大运行最终都会通过一个离子。

```mol
possible transported = passed(I, C)
each possible from_each = transported
inevitable if_no_closing = transported without close
always at_most_once = Delivered <= 1
never premature = passed(I, C) & Delivered == 0
```

| 声明 | 检查的问题 |
| --- | --- |
| `possible` | 至少一个初态是否存在一条到达目标的路径？等价于 `query any` |
| `each possible` | 每个初态是否各有一条到达目标的路径？等价于 `query each` |
| `inevitable` | 从每个初态出发，所有极大运行是否最终命中当前状态目标？无公平性假设，考虑死锁和无限循环 |
| `always` 或 `invariant` | 每个可达状态、每组参数绑定是否都满足条件？ |
| `never` | 是否没有可达状态及参数绑定满足所列条件？ |

前三种形式可以直接复用先前命名的查询目标和已有干预，也可追加 `without`。必达结果在报告的 `inevitable[name]` 中，`analysisIndex` 指向 `mustReach` 的逐案证书，不在 `queries` 中重复生成一个存在路径的结果。与 `--must-reach` 相同，NO 是已判定的查询答案。需要强制要求 YES 时，在研究清单中断言 `["inevitable", "if_no_closing", "verdict"]` 为 `"YES"`。必达声明已有全路径语义，不能再对它写 `expect reachable` 或 `expect unreachable`。

可以直接写 `invariant conserved = Mono + 2 * Dimer == 32`。它生成的违反条件与旧写法 `invariant conserved = not (Mono + 2 * Dimer != 32)` 相同。正向合取会逐项查找反例，可能产生多份独立证书。逻辑名称的 `status` 汇总各分项，`parts` 列出分项名称，`partStatus` 和 `violation` 保存第一项结果。后续分项以 `.2` 等后缀区分。报告的 `decisivePart` 指向决定失败或未决的分项。计数比较、成员计数、关系、枚举状态和唯一键空缺都可以直接检查。没有可用补条件的表达式（如轨道相邻性）需要用 `never` 明确写出禁态。

## 引用证明与查看依据

```mol
theorem mass = NA + NB + NC + ND == initial(NA + NB + NC + ND)
    by induction
invariant conserved = NA + NB + NC + ND == 32
lemma upper_bound = NB + ND <= 32
    by linear using conserved
possible split33 = NB >= 17 & ND >= 16
#dependencies split33
#assumptions upper_bound
#evidence mass
```

`using` 后引用先前声明的线性性质，多项用逗号分隔。声明本身不赋予前提可信性。只有通过核查的结论才能用于推理。三种 `#` 指令放在所查目标的声明之后，分别查看证明依赖、建模假设和证据。一般注释仍用 `#` 加空格书写。
