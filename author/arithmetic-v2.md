# 条件归纳、整数推理与规律发现

在 Molish 根目录运行以下三个示例。命令沿用默认预算。

```sh
bin/molish check examples/author/phase-pump.mol -o pump.json
bin/molish check examples/author/modular-dimers.mol -o dimers.json
bin/molish check examples/author/discover-balances.mol -o balances.json
```

## 按构象证明交换比例

[钠钾泵模型](../examples/author/phase-pump.mol)的初态最多支持 300 个正向循环。若每个循环依次经历 4 次状态改变，逐步走完整条轨迹需要 1,200 步。要检查每次复位后的交换比例，可以按构象做归纳。

```mol
theorem ratio = when is(Gate, inward) then 2 * NaOut == 3 * KIn by induction
invariant exchange_at_reset = not (is(Gate, inward) & 2 * NaOut != 3 * KIn)
```

记 D = 2 × NaOut − 3 × KIn。每次释放 Na 使 D 增加 6，每次释放 K 使 D 减少 6。其余两步保持 D 不变。核查器逐一验证下表的初始值、所有允许的构象转换与复位结论。

| Gate | D |
| --- | ---: |
| inward | 0 |
| sodium_occluded | 0 |
| outward | 6 |
| potassium_occluded | 6 |

第一行声明单独的归纳命题。第二行按常规不变量检查，求解器可以自动复用同一种证明方法。两者的证明都从当前模型的各个已声明初态出发。若另行改变了初始库存或泵构象，就需要重新检查。要证明针对任意初始计数的无条件性质，可使用 [initial(E) 归纳定理](induction.md)。

条件必须是一个固定枚举槽的 `is` 测试，结论支持同单位线性比较。每个可达构象只记录一个确定的差值。构造转换图时忽略其他守卫、容量和绑定限制，保留可能出现的额外边。如果这些边也能通过检查，结论自然覆盖原模型。若同一构象对应不同差值，或某条边的差值变化依赖其他计数，当前方法可能无法证明。触发构象不在投影表内时，`triggerInProjection` 为假，此时条件性质可以空真。触发构象在表内也不能单独证明它实际可达，可另写 `possible` 查询。

## 整数计数和余数

在[可逆二聚模型](../examples/author/modular-dimers.mol)中，4,096 个游离单体只能成对结合和解离。每条规则改变单体数的幅度都是 2。

```mol
invariant parity = Mono % 2 == 0
possible odd = Mono == 4095
possible even = Mono == 4094
```

`parity` 通过核查。即使删去这条声明，求解器也能直接排除 `odd`。它核查初态和每条规则的增量，确定计数始终为偶数。`even` 只需要一次结合即可满足。余数相符只代表这项限制没有排除目标，可达性仍由具体见证证明。

直接声明的语法是 `invariant name = E % m == r`。百分号左边的整个同单位线性表达式参与取模。模数 m 至少为 2，余数满足 0 ≤ r < m。此处也可以使用 `always` 或带 `by induction` 的 `theorem`。普通状态查询的等式不需要写取模语法。

若规则更新量含变量，求解器把变化式写成常数加各计数器的加权和。只有常数和所有系数都能被 m 整除，才用此法断言余数不变。普通等式将两侧变量项移到一侧，把常数移到另一侧。求解器可从所有规则变化式的整数系数中提取最大公约数，再检查初态余数是否与目标要求冲突。

## 从规则发现候选规律

[自动发现模型](../examples/author/discover-balances.mol)中没有预先写入任何守恒律。加入以下指令即可请求三类分析。

```mol
#discover conservation
#discover invariants
#discover dependencies
```

- `conservation` 把计数器按单位分组，为每条规则的常数变化和各变量变化分别建立齐次线性方程，使用有理数消元寻找可用的非负整数权重。例中可得到 Free + 2 × Complex 守恒。
- `invariants` 也会检查单个计数器的单调性，以及所有已声明初态共同满足的余数。例中 Free 始终为偶数。
- `dependencies` 列出规则读取的固定槽、关系及计数器，以及可能写入这些资源的规则。静态事实可以没有写入者。此表按资源匹配，不证明某次事件实际发生，也不证明某条规则不可替代。因果必要性仍需干预分析。

候选守恒和单调性按普通归纳定理核查。余数按各初态核查。只允许通过核查的结论参与后续推导。发现有独立的工作量上限，遇到上限时返回已有候选和未完成标志。完成一次发现只表示上述候选生成策略已运行完毕，不能保证找出全部成立的规律。

## 机器记录和核查范围

常规状态结果继续使用原查询与结果封包。案例 10 的证明是 `[slotIndex, comparisonIndex, rows]`，两个索引都指向原目标合取里的条件。表中每行为 `[phase, sign, magnitude]`，按构象码递增，sign 为 1 表示负数，不允许负零。验证器检查差值与初态一致，逐条检查转移是否保持差值表，并在指定构象下排除目标中的比较。案例 11 的证明是 `[comparisonIndex, modulus]`，验证器重算余数和整除性。两种案例均计入 1 个状态，检查费用分别为 1 + (表长 + 1) × 规则数和 1 + 规则数。

显式条件定理和取模声明使用种类 17 的命题与种类 18 的结果。命题载荷为 `[modelDigest, record, maxChecks]`。条件命题的 record 为 `[name, 0, slotGuard, comparison]`，取模命题为 `[name, 1, expression, modulus, residue]`。结果载荷为 `[modelDigest, queryDigest, verdict, cases]`。每个案例是 `[initialDigest, kind, proof]`，按模型初态的规范顺序排列。

- 案例种类 0 表示性质已证，proof 是条件归纳的构象表或取模性质的空数组。取模验证器直接从原规则重算变化式。
- 案例种类 1 表示存在反例，proof 为实际触发的 `[ruleId, binding]` 序列。验证器从对应初态重放每个事件，并检查终点确实违反命题。
- 总体结果码 0 要求覆盖所有初态，1 需要至少一个反例，2 表示未决。无法完成归纳时可在预算内搜索反例。没有反例并不足以判定通过。

二进制核查时使用原模型、所需命题和结果三份文件。完整报告可运行 `bin/molish verify pump.json --source examples/author/phase-pump.mol` 重现。
