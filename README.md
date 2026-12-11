# Molish

> **一门用于描述、查询和重放分子与细胞机制的声明式语言。** 用规则描述机制，检查干预如何改变可达状态，并重放经过核查的事件轨迹。
>
> **A declarative language for molecular and cellular mechanisms.** Describe a mechanism as rules, check how an intervention changes what can happen, and replay a verified sequence of events.

[![Molish v1.1](https://img.shields.io/badge/Molish-v1.1-34785a)](https://github.com/Waylon524/Molish/releases/tag/v1.1)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776ab)](#quick-start)
[![Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue)](LICENSE)

[中文文档](#中文) · [English Documentation](#english) · [模型与证书格式 / Model and certificate formats](engine/Molish-v1.0-spec.md) · [示例轨迹 / Example trace](engine/enzyme-trace.json)

---

## 中文

**当前源码为 v1.2.0。** 在仓库根目录运行 `bin/molish check examples/author/transfer-proofs.mol --dependencies split33`，可查看从守恒律到区室容量上限的组合证明，并重放相邻可达目标的 62 步见证。[新语法与示例](docs/releases/v1.2.md) · [证明复用](author/proofs.md) · [符号归纳](author/induction.md) · [谓词与路径性质](author/constructs.md) · [证据追踪](author/dependencies.md)

以下下载链接与基准表保留已发布的 v1.1 版本。要运行新示例，请使用当前源码或从当前提交构建的 v1.2.0 包。

[快速开始](#快速开始) · [基准成绩](#基准成绩) · [核心特性](#核心特性) · [仓库结构](#仓库结构) · [验证与贡献](#验证与贡献)

### 快速开始

用 `.mol` 描述模型中的实体、事实、规则和要检验的问题。编译器生成 MolIR，求解器搜索可达状态，验证器复核见证或不可达证明。运行以下命令需要 Python 3.9 或更高版本，只使用标准库。

```sh
curl -fLO https://github.com/Waylon524/Molish/releases/download/v1.1/molish-1.1.0.tar.gz
curl -fLO https://github.com/Waylon524/Molish/releases/download/v1.1/molish-1.1.0.tar.gz.sha256
shasum -a 256 -c molish-1.1.0.tar.gz.sha256
tar -xzf molish-1.1.0.tar.gz
cd molish-1.1.0
bin/molish --version
bin/molish check examples/author/receptor-ligand.mol
```

解压后可将 `bin` 加入 PATH。在 Windows 上可用 `python bin/molish`。此包包含 v1.1 编译器、核查器和标准库。模型与查询沿用 v1.0 二进制封包。新增的计数和容量证明须用 v1.1 核查器读取。[v1.1 发布说明](docs/releases/v1.1.md)

命令行下载包附带快速入门、五任务研究和基准测量的输入。要运行本页的其他示例或动画，请使用[完整源码](https://github.com/Waylon524/Molish/tree/v1.1)。

在这个模型中，R1 和 R2 都能识别 L2，初态只有 L1 在场。下面两个查询来自示例文件。

```mol
query shared_ligand(l: Ligand) = recognizes(R1, l) & recognizes(R2, l)
query block_pair = is(Activity, R1, active) without activate(R1, L1)
```

第一个查询返回 `l=L2`。第二个只阻断 R1–L1 这一对，结果为 `NO`。在模型中追加 `initial is(Availability, L2, present)`，同一查询会得到 `activate(R1, L2)` 的一步见证。[作者指南](author/README.md) · [网站介绍](https://molstage.com/molish)

| 想核查的问题 | 可运行的模型 |
| --- | --- |
| 关掉一种开门途径，或禁止通道进入开放状态，离子还能通过吗？ | [固定状态槽干预](examples/author/channel-gating.mol) |
| 哪几组规则各自足以让离子通过？所有运行最终都会通过吗？ | [替代机制与见证子序列](author/README.md#找出同一目标的替代机制) · [全路径判定](author/README.md#判断所有运行是否最终达到目标) |
| 哪两个不同的复合体共享一个亚基？ | [类型变量与实体身份](examples/author/complex-subunit.mol) |
| 一个亚基能否同时加入两个复合体？哪些来源支持或反对同一事实？ | [动态关系、唯一键与证据](examples/author/reversible-assembly.mol) |
| 环境改变后，哪些证据仍适用于同一步？ | [用只读初态限定每条断言](examples/author/assembly-context.mol) |
| 哪个受体或配体当前游离？ | [用 `none` 检查结合关系的两端](examples/author/receptor-occupancy.mol) |
| 哪些酶、底物和辅因子组合相容？ | [三元静态事实](examples/author/cofactor-compatibility.mol) |
| 播放器怎样读取模型声明的氢键原子对？ | 对[氢键示例](examples/author/hydrogen-bonds.mol)运行 `check --static-relation hbond -o report.json`，读取 `staticRelations.hbond`。 |
| 从任一初态或每个初态都能到达目标吗？资源总量是否守恒？ | [带单位的计数与多初态](examples/author/resource-pool.mol) |
| 二聚或跨区室转运怎样保持总量？ | [单体与二聚体](examples/author/dimerization.mol) · [四区室转运](examples/author/compartment-transfer.mol) · [逐条规则核查守恒等式](author/README.md#线性守恒证明) |
| 同一起点能否启动两次？剪接的两个反应能否逆序发生？ | [事件次数、先后顺序和可核查的反例](author/README.md#查询事件次数与先后顺序) · [四个机制的完整对照](examples/author/mechanism-trials.md) |
| 如何核查两个事件用了同一份分子？在每种初态下结论怎样？ | [SUMO 的共享绑定、钙联蛋白的局部证明及铁响应逐案对照](examples/author/mechanism-trials-2.md) |
| 哪些亲本组合可达？哪几条规则合起来足以阻断产物？一个模板上有几份不同亚基？ | [跨轨迹绑定、最小阻断组合与成员计数](author/README.md#跨轨迹检验绑定与干预组合) |
| 怎样把实测值送入模型？两个候选在多大误差下第一次分不开？起点未知时能否对齐？ | [定量输入和可选分析](author/README.md#用实测值生成模型初态) · [ATP 合酶验证案例](examples/author/rotary-literature/README.md) |
| 哪种初态能清除胞质钙？通道关闭前的 cGMP 是多少？最近的光脉冲是哪一种？ | [按初态断言、事件前态与最近事件](examples/author/mechanism-trials-4.md#语言实现与验收) |
| 怎样把已经核查的接触变化投影到动画中？ | [32 站步进模型](examples/author/kinesin-32.mol) · [共享播放器](replay/) |

`check -o report.json` 保存模型、查询、证书和命名绑定。返回 `UNKNOWN` 表示当前预算不足以判定。要单独导出模型，可运行 `python3 engine/molish.py compile examples/author/receptor-ligand.mol -o receptor.cbor`。

用 `python3 engine/molish.py check examples/author/reversible-assembly.mol --explain` 查看每一步满足的条件、唯一键的变化和相关来源。

用 `python3 engine/molish.py check examples/author/competitive-inhibition.mol --observe recovery bound Form --explain` 追踪占位与底物形态。第 3 步催化使 `Form` 从 `raw` 变为 `product`，第 4 步释放产物的前提可追溯至第 3 步。[观察已核查见证](author/README.md#按生物事实观察见证)

用 `python3 engine/molish.py check examples/author/channel-gating.mol --compare transported via_voltage --compare transported without_opening` 比较同一初态下的离子通行。禁用信号开门后可经电压开门通行。禁止进入开放态后，从关闭初态无法通行。资源池等模型还可通过 `--explain` 查看计数条件从哪一步起持续成立。[干预对照](author/README.md#对照同一目标的干预结果)

用 `python3 engine/molish.py check examples/author/cofactor-compatibility.mol --bindings combinations` 列出见证终点的相容组合。报告注明初态、终点以及是否已列全。

#### 重放酶促示例

```sh
python3 engine/export_enzyme.py enzyme-trace.json
```

示例从 3 个游离底物开始，用实体 ID `101` 跟踪同一个酶。运行一次即可比较正常机制和禁用转化规则后的机制。示例中的计数是离散模型值，每一步表示一次规则应用。

| 情况 | 事件轨迹 | 能否到达产物释放状态 |
| --- | --- | --- |
| 正常 | 游离 → 结合 → 转化 → 释放 | 能。事件见证记录了到达释放的合法步骤，最终有 2 个游离底物和 1 个已释放产物。 |
| 禁用转化 | 游离 → 结合 | 不能。结果保留一条到达结合的见证，以及一份独立的闭包证书，用来核查该初态下无法到达释放。 |

在生成的 JSON 中，`scenarios.normal` 和 `scenarios.blocked` 对应两种情况。`steps` 记录实体 ID、状态、计数、触发规则与证据，`targetReached` 回答释放是否可达，`proof` 保存可供核查的 CBOR 封包。[默认输入](engine/enzyme.json) · [预生成结果](engine/enzyme-trace.json)

要尝试其他初态，把默认输入另存为 `my-enzyme.json`，修改其中的 `entityId`、`region` 或 `initialSubstrate`。这三个字段是酶促示例导出器的配置，通用模型格式见[封包规范](engine/Molish-v1.0-spec.md)。

```sh
cp engine/enzyme.json my-enzyme.json
# 编辑 my-enzyme.json，然后重新导出。
python3 engine/export_enzyme.py --source my-enzyme.json my-trace.json
```

### 基准成绩

在第 5、6 轮中，Molish v1.1 在默认预算内给出了全部 78 道可达性题的答案。47 条肯定见证均达到参考最短步数，31 份不可达证明均可离线核查。下表只统计双方实际完成的同题。

| 可达性问题 | Molish v1.0 | Molish v1.1 | BNGL / BioNetGen 2.9.3 + 分析脚本 |
| --- | ---: | ---: | ---: |
| 多个受体争用有限配体 | 15/16 | 16/16 | 16/16 |
| 只有指定受体与配体能够结合 | 19/30 | 30/30 | 30/30 |
| **正确判定 / 同题数** | **34/46** | **46/46** | **46/46** |

两边逐题一致，23 个可达、23 个不可达。v1.0 的其余 12 题返回 `UNKNOWN`。Molish 直接给出见证或证明。BioNetGen 生成具名反应网络，脚本通过状态遍历或相容配对分析求出答案。另外 32 道分子加工题仅计入 Molish 总成绩。例如，四种配体中的两种只能结合 R1 时，v1.1 用 104 字节证明最多只能同时形成三对。加入 R2–L4 后，同一查询得到四步结合见证。[逐题成绩与复跑命令](benchmarks/v1.1/) · [32 受体模型](benchmarks/v1.1/models/bottleneck-32.mol) · [增加一条相容关系后的模型](benchmarks/v1.1/models/bridge-32.mol)

| 一秒内结合的概率 | 解析值 | Molish + PRISM 4.11 | BioNetGen 原生随机模拟（95% 区间） |
| --- | ---: | ---: | ---: |
| 有效速率 1/s | 63.2121% | 63.2121% | 64.36%（62.26%–66.40%） |
| 有效速率 2/s | 86.4665% | 86.4665% | 85.84%（84.26%–87.28%） |

两题都从各一个游离分子开始。Molish 的可选适配器调用 PRISM 数值求解。BioNetGen 每档采样 2,048 条独立轨迹，两个区间均覆盖解析值。在另一个单个位点竞争模型中，Molish + PRISM 算出一秒内 A、B 先占位的概率分别为 31.6738% 和 63.3475%，该题仅与解析值对照。[定量输入和结果](benchmarks/v1.1/#one-second-binding)

### 核心特性

- **机制建模。** 用有稳定 ID 的实体表示分子、复合体和区室，用类型化关系、状态槽和有界计数器表达结合、转运与调节。可复用的规则模板声明参与者类型、守卫和效果。规则与模块的守卫基于同一前态求值，效果作为一次状态变化提交。
- **查询与干预。** 从指定初态搜索目标，可以禁用整条规则或某个具体绑定。事件见证记录可重放的路径。闭包证书列出一组包含初态、在干预下对允许后继封闭且不含目标的状态。当一个必要条件在初态为假，且任何允许的规则都无法使它成立时，也可用该条件的索引证明不可达。下游查询可给出推理链，逐条核对每个可能产生目标的规则缺少哪个必要条件。若查询要求两个不同配体占据同一位点，键冲突证书可直接指出冲突条件和模型声明的唯一键。
- **版本与来源。** Molish 支持按摘要锁定可复用定义，记录假设、观测和文献等证据，按上下文筛选适用断言，并核查单条轨迹从细粒度模型到粗粒度模型的投影。机器封包采用确定性 CBOR，以 SHA-256 摘要绑定模型、查询和结果。
- **重放与可视化。** 宿主可以通过实体 ID 和区室名把已核查的轨迹绑定到场景。规范定义了面向 Molstage 等宿主的 3D 重放清单和带证据引用的知识图谱快照。TypeScript 空间运行时按宿主提供的区域约束和随机种子，生成可复现的群体位置与插值轨迹。

Molish v1.1 编译器将 MolIR 直接写入模型包。模型、查询和证书使用同一 v1.0 格式。Python 参考实现面向小型、显式初态模型。物理时间、扩散和反应速率由外部定量模型定义，SBML / BNGL 部分目前只定义适配资格检查。[模型与证书格式](engine/Molish-v1.0-spec.md) · [空间运行时说明](spatial/README.md)

对于单一初态的普通状态查询，可选 PRISM 适配器读取独立的具名绑定速率配置，计算在指定秒数内首次达到目标的概率。[PRISM 适配器](adapters/prism/README.md)

### 仓库结构

| 路径 | 内容 |
| --- | --- |
| [格式规范](engine/Molish-v1.0-spec.md) | 模型封包、MolIR 执行语义和可复现的编码向量 |
| [有限状态核心](engine/finite.py) | 规则绑定、状态变更和可达性搜索 |
| [模型封包参考实现](engine/molir.py) | 封包装配、证明核查、轨迹投影与快照 |
| [酶促示例导出器](engine/export_enzyme.py) | 从示例配置构建模型并导出经过核查的轨迹 |
| [空间群体运行时](spatial/README.md) | 独立的 TypeScript 模块与宿主接入示例 |

### 验证与贡献

在仓库根目录运行以下命令，核查 MolIR 核心与模型封包是否符合规范，测试作者语言和酶促示例，并逐字节重建默认轨迹。

```sh
python3 engine/verify_core.py
python3 engine/verify_format.py
python3 -m unittest discover -s engine
python3 engine/export_enzyme.py | cmp - engine/enzyme-trace.json
```

欢迎报告可复现的模型、编码或验证问题。涉及规则语义时，请附上初态、目标查询、干预条件和预期结果。修改封包或规则语义时，请同步更新规范、编码向量与相关检查。

---

## English

**This source tree contains v1.2.0.** Run `bin/molish check examples/author/transfer-proofs.mol --dependencies split33` for a checked chain of linear bounds and a 62-step witness for the adjacent feasible target. See [new language features and examples](docs/releases/v1.2.md). The published downloads and benchmarks below refer to v1.1.

[Quick start](#quick-start) · [Benchmark results](#benchmark-results) · [Core features](#core-features) · [Repository layout](#repository-layout) · [Verification and contributions](#verification-and-contributions)

### Quick start

Write entities, facts, rules and questions in a `.mol` file. The compiler produces MolIR, the solver searches reachable states, and the verifier checks the witness or proof of unreachability. The CLI uses Python 3.9 or later and the standard library.

```sh
curl -fLO https://github.com/Waylon524/Molish/releases/download/v1.1/molish-1.1.0.tar.gz
curl -fLO https://github.com/Waylon524/Molish/releases/download/v1.1/molish-1.1.0.tar.gz.sha256
shasum -a 256 -c molish-1.1.0.tar.gz.sha256
tar -xzf molish-1.1.0.tar.gz
cd molish-1.1.0
bin/molish --version
bin/molish check examples/author/receptor-ligand.mol
```

Add the extracted `bin` directory to PATH if desired. On Windows, run `python bin/molish`. The v1.1 CLI includes the compiler, verifier and author library. Models and queries retain the v1.0 binary envelope. The new count and capacity proofs require the v1.1 verifier. [Release notes](docs/releases/v1.1.md)

The CLI download includes inputs for the quick start, five-task study and benchmarks. Use the [full source tree](https://github.com/Waylon524/Molish/tree/v1.1) for the other examples and animation demos on this page.

In this model, both R1 and R2 recognize L2. Only L1 is initially present. Try these two queries from the file.

```mol
query shared_ligand(l: Ligand) = recognizes(R1, l) & recognizes(R2, l)
query block_pair = is(Activity, R1, active) without activate(R1, L1)
```

The first returns `l=L2`. The second blocks the R1–L1 activation event and returns `NO`. Add `initial is(Availability, L2, present)` to the model and the same query returns a one-step witness through `activate(R1, L2)`. [Author guide (Chinese)](author/README.md) · [Website introduction](https://molstage.com/en/molish)

| Question | Runnable model |
| --- | --- |
| Can an ion still pass if one opening mechanism is disabled, or if the channel cannot enter its open state? | [State-entry interventions](examples/author/channel-gating.mol) |
| Which two distinct complexes share a subunit? | [Typed variables and entity identity](examples/author/complex-subunit.mol) |
| Can a subunit join two complexes at once? Which sources support or oppose a fact? | [Dynamic relations, unique keys and evidence](examples/author/reversible-assembly.mol) |
| Which evidence applies to the same step under different conditions? | [Claims scoped to a read-only initial context](examples/author/assembly-context.mol) |
| Which receptor or ligand is currently free? | [Test either end of a binding relation with `none`](examples/author/receptor-occupancy.mol) |
| Which enzyme, substrate and cofactor combinations are compatible? | [Ternary static facts](examples/author/cofactor-compatibility.mol) |
| How can a player read the declared hydrogen-bond pairs? | Run `check --static-relation hbond -o report.json` on the [atom-pair example](examples/author/hydrogen-bonds.mol) and read `staticRelations.hbond`. |
| Is a target reachable from any or from every initial state? Is the total conserved? | [Unit-checked counters and multiple initial states](examples/author/resource-pool.mol) |
| How do dimerization and transport preserve a weighted total? | [Monomers and dimers](examples/author/dimerization.mol) · [Four compartments](examples/author/compartment-transfer.mol). Run `check --explain` to see each rule’s weighted updates. |
| Can the same replication origin fire twice? Can the splicing reactions occur in reverse order? | [Event counts, ordering and verified counterexamples (Chinese)](author/README.md#查询事件次数与先后顺序) · [Four worked mechanisms (Chinese)](examples/author/mechanism-trials.md) |
| Do both events involve the same molecule? What happens in each initial state? | [SUMO event bindings, local calnexin proofs and per-case iron responses (Chinese)](examples/author/mechanism-trials-2.md) |
| Which parental combinations can occur? Which sets of disabled rules block a product? How many distinct subunits occupy one template? | [Binding coverage, minimal blocking sets and member counts (Chinese)](author/README.md#跨轨迹检验绑定与干预组合) |
| How do measured inputs change a model? At what tolerance do candidates first overlap? Can two cycles align with unknown origins? | [Quantitative inputs and optional analyses (Chinese)](author/README.md#用实测值生成模型初态) · [ATP synthase examples (Chinese)](examples/author/rotary-literature/README.md) |
| Which rule sets suffice for transit? Does every maximal run eventually transport the ion? | [Minimal supports and replayable witness subsequences (Chinese)](author/README.md#找出同一目标的替代机制) · [Universal eventual reachability (Chinese)](author/README.md#判断所有运行是否最终达到目标) |
| Which initial conditions permit calcium clearance? Can a channel close while cGMP is high? Which light pulse occurred most recently? | [Scoped expectations, event preconditions and latest events (Chinese)](examples/author/mechanism-trials-4.md#语言实现与验收) |
| How can a verified contact trace drive an animation? | [32-station kinesin model](examples/author/kinesin-32.mol) · [Shared player](replay/) |

Use `check -o report.json` to save the model, query, proof and named bindings. An `UNKNOWN` result means that the search budget was insufficient. To export just the model, run `python3 engine/molish.py compile examples/author/receptor-ligand.mol -o receptor.cbor`.

Run `python3 engine/molish.py check examples/author/reversible-assembly.mol --explain` to see the conditions met, the unique keys that changed and the relevant sources at each step.

Run `python3 engine/molish.py check examples/author/cofactor-compatibility.mol --bindings combinations` to list the compatible combinations at the witness endpoint. Each list identifies its initial case and endpoint and indicates whether enumeration was complete.

Run `python3 engine/molish.py check examples/author/competitive-inhibition.mol --observe recovery bound Form --explain` to follow active-site occupancy and substrate form. Catalysis changes `Form` from `raw` to `product` at step 3. The product-release guard at step 4 points back to step 3. [Witness observations (Chinese)](author/README.md#按生物事实观察见证)

Run `python3 engine/molish.py check examples/author/channel-gating.mol --compare transported via_voltage --compare transported without_opening` to compare ion transit from the same closed initial gate. Blocking signal-mediated opening leaves a voltage-mediated route. Blocking entry into the open state prevents transit. For resource models, `--explain` also reports the step from which each counter condition has held continuously. [Intervention comparisons (Chinese)](author/README.md#对照同一目标的干预结果)

#### Replay the enzyme example

```sh
python3 engine/export_enzyme.py enzyme-trace.json
```

The example starts with three free substrate molecules and follows the same enzyme, entity `101`. One run compares the mechanism with and without the conversion rule. The counts are discrete model values, and each transition represents one rule application.

| Scenario | Event trace | Is product release reachable? |
| --- | --- | --- |
| Normal | Free → bound → converted → released | Yes. An event witness records a valid path to release, ending with two free substrate molecules and one released product. |
| Conversion disabled | Free → bound | No. The result includes a witness for binding and a separate closure certificate that proves release is unreachable from this initial state. |

In the exported JSON, `scenarios.normal` and `scenarios.blocked` contain the two cases. `steps` records entity IDs, states, counts, rules, and evidence. `targetReached` answers the release query, and `proof` contains the CBOR packages used for verification. [Default input](engine/enzyme.json) · [Pre-generated result](engine/enzyme-trace.json)

To try a different initial condition, copy the default input to `my-enzyme.json` and edit `entityId`, `region`, or `initialSubstrate`. These fields configure the enzyme exporter. For the general model format, see the [model format specification (Chinese)](engine/Molish-v1.0-spec.md).

```sh
cp engine/enzyme.json my-enzyme.json
# Edit my-enzyme.json, then export the trace.
python3 engine/export_enzyme.py --source my-enzyme.json my-trace.json
```

### Benchmark results

Molish v1.1 resolved all 78 reachability queries in rounds 5 and 6 at the default budget. All 47 witnesses matched the reference shortest path lengths, and all 31 proofs of unreachability passed offline verification. The paired scores cover the queries run in both systems.

| Reachability question | Molish v1.0 | Molish v1.1 | BNGL / BioNetGen 2.9.3 + analysis script |
| --- | ---: | ---: | ---: |
| Receptors competing for a limited ligand pool | 15/16 | 16/16 | 16/16 |
| Binding restricted to compatible receptor–ligand pairs | 19/30 | 30/30 | 30/30 |
| **Correct decisions / paired queries** | **34/46** | **46/46** | **46/46** |

Both methods agreed on 23 reachable and 23 unreachable targets. The remaining 12 v1.0 answers were `UNKNOWN`. Molish returns a witness or a proof. BioNetGen generates a named reaction network, which a script traverses or analyzes for compatible matchings. The other 32 queries concern processing individual molecules and count only toward the Molish total. In the 32-receptor model, two of four ligands compete exclusively for R1. A 104-byte certificate proves that at most three pairs can form at once. Allowing R2–L4 produces a four-step witness for the same target. [Per-query results and reproduction](benchmarks/v1.1/) · [Original model](benchmarks/v1.1/models/bottleneck-32.mol) · [One extra binding pair](benchmarks/v1.1/models/bridge-32.mol)

| Probability of binding within one second | Analytic | Molish + PRISM 4.11 | BioNetGen native stochastic simulation (95% interval) |
| --- | ---: | ---: | ---: |
| Effective rate 1/s | 63.2121% | 63.2121% | 64.36% (62.26%–66.40%) |
| Effective rate 2/s | 86.4665% | 86.4665% | 85.84% (84.26%–87.28%) |

Both models start with one free molecule of each type. The optional Molish adapter invokes PRISM for numerical model checking. BioNetGen sampled 2,048 independent trajectories at each rate. Both intervals include the analytic value. In a separate single-site competition, Molish + PRISM computed a 31.6738% chance of A binding first within one second and 63.3475% for B. This case was checked against its analytic solution. [Quantitative inputs and results](benchmarks/v1.1/#one-second-binding)

### Core features

- **Mechanism models.** Give molecules, complexes, and compartments stable IDs. Use typed relations, state slots, and bounded counters to describe binding, transport, and regulation. Reusable rule templates declare typed participants, guards, and effects. Rule and module guards evaluate against the same pre-state, and effects apply as one state transition.
- **Queries and interventions.** Search for a target from a given initial state and disable whole rules or individual bindings. An event witness records a replayable path. A closure certificate identifies a set that contains the initial state, is closed under the allowed transitions, and excludes the target. A compact certificate can instead identify a required ground condition that is initially false and that no permitted rule can establish. For downstream outcomes, a proof chain identifies a missing prerequisite for each rule that could produce the goal. When a query requires two distinct ligands at a single-occupancy site, a key-conflict certificate identifies the incompatible conditions and the declared key.
- **Versions and provenance.** Molish pins reusable definitions by digest, records evidence such as assumptions and observations, filters claims by context, and checks the projection of a single trace from a fine-grained model to a coarser one. Deterministic CBOR provides the machine format, and SHA-256 digests bind models, queries, and results.
- **Replay and visualization.** Host applications can bind checked traces to scenes using entity IDs and compartment names. The specification defines 3D replay manifests for hosts such as Molstage, along with knowledge-graph snapshots that reference evidence. The TypeScript spatial runtime uses host-defined region constraints and a seed to reproduce particle positions and interpolate their motion.

The v1.1 compiler embeds MolIR directly in the model. Models, queries and certificates share the v1.0 format. The Python reference implementation targets small models with explicit initial states. Physical time, diffusion, and reaction rates belong to external quantitative models. The SBML and BNGL provisions currently cover eligibility checks for mapping. [Model and certificate formats (Chinese)](engine/Molish-v1.0-spec.md) · [Spatial runtime guide (Chinese)](spatial/README.md)

The optional PRISM adapter takes an ordinary single-initial-state query and a separate rate configuration. It computes the probability of reaching the named goal within a specified number of seconds. [PRISM adapter](adapters/prism/README.md)

### Repository layout

| Path | Contents |
| --- | --- |
| [Format specification](engine/Molish-v1.0-spec.md) | Model packages, MolIR execution semantics, and reproducible encoding vectors |
| [Finite-state core](engine/finite.py) | Rule binding, state updates, and reachability search |
| [Model package reference implementation](engine/molir.py) | Package assembly, proof checking, trace projection, and snapshots |
| [Enzyme example exporter](engine/export_enzyme.py) | Builds a model from the example configuration and exports verified traces |
| [Spatial population runtime](spatial/README.md) | Standalone TypeScript module with a host integration example |

### Verification and contributions

Run these commands from the repository root to check conformance of the MolIR core and model package format, test the author language and the enzyme example, and reproduce the default trace byte for byte.

```sh
python3 engine/verify_core.py
python3 engine/verify_format.py
python3 -m unittest discover -s engine
python3 engine/export_enzyme.py | cmp - engine/enzyme-trace.json
```

Reports about models, encodings, or verification are welcome. For a rule semantics issue, include the initial state, target query, intervention, and expected result. Changes to the package format or rule semantics should update the specification, encoding vectors, and relevant checks together.

---

## 许可证 / License

[Apache License 2.0](LICENSE)
