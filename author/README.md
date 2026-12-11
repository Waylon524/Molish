# Molish 作者语言

用名称声明实体、位点、局部规则和可达性查询。Molish v2.0 编译器将 MolIR 直接写入模型包。肯定结果可重放每一步事件和增量。对否定结果，`verify_key_conflict` 检查查询条件是否在同一关系键上冲突，`verify_unwritten` 检查目标条件是否缺少允许的写入，`verify_chain` 沿规则前提核查下游目标为何不可达，`verify_conservation` 核查规则是否保持计数等式，`verify_closure` 核查包含初态、排除目标且对后继封闭的状态集合。

## v2.0 建模与证明

- [条件归纳、整数推理与规律发现](arithmetic-v2.md)从钠钾泵的构象和二聚体的计量关系入手。
- [群体对称约简](populations.md)在保留具名干预和见证的同时，减少需要检查的状态。
- [开放关系](open-world.md)区分未知事实和求解未完成，列出改变结论的配对。
- [事件时序](response.md)检查同一参与者在不同事件之间的响应、顺序和重复要求。
- [组合机制与跨尺度安全性](modules.md)通过端口复用模块，检查其他模块的干扰和粗细模型之间的映射。
- [交互式证明](proof-session.md)演示如何读取未决目标、提交引理并取得可复核的证书。

## 基础语法与证明

- [复用已核查的结论](proofs.md)介绍四区室守恒、引理和组合证书。
- [符号归纳](induction.md)展示如何证明不同初始分子数下的守恒与单调性。
- [谓词、模块和性质声明](constructs.md)介绍多行书写、直接不变量、可达与必达。
- [依赖和证据](dependencies.md)区分一条见证所用的规则、干预验证的必要条件和文献依据。

## 编译与运行

在仓库根目录执行，Python 3.9 或以上即可。

```sh
python3 engine/molish.py compile examples/author/kinesin.mol -o /tmp/kinesin.cbor
python3 engine/molish.py check examples/author/kinesin.mol -o /tmp/kinesin.json
python3 engine/molish.py check examples/author/competitive-inhibition.mol
python3 engine/molish.py check examples/author/protein-activation.mol
python3 engine/molish.py compile examples/author/protein-processing-32.mol -o /tmp/proteins.cbor
python3 engine/molish.py symbols /tmp/proteins.cbor
```

JSON 保存完整模型、查询和结果的十六进制 CBOR、初态摘要、经过核查的逐步状态及规则绑定。查询的 `YES`、`NO`、`UNKNOWN` 分别表示该初态下可达、已证明不可达、预算内未能判定。每个查询默认最多检查 100,000 组候选绑定，纳入 1,024 个状态，案例证书最多 65,536 字节。`--max-checks 1` 可以观察预算耗尽的结果。

动粒检查点、核输入、RNA 剪接和复制许可的四份模型可以直接运行。每个例子都有一次故意改错的对照，用于检查查询能发现什么、哪条不变量能给出具体反例。[四个机制的试写与结果](../examples/author/mechanism-trials.md)

核小体装配、SUMO 交接、钙联蛋白循环、钠钾泵和铁响应元件另有一组对照，检验跨事件的分子身份、转运计量和初态选择对结论的影响。[五个机制的试写与规模实验](../examples/author/mechanism-trials-2.md)

四分体互换、Igf2/H19 印记、磷酸葡萄糖变位酶、转氨酶和 ATP 再生的五组对照，展示如何从同一终产物区分来源、亲本及反应路径。[遗传学与生物化学试写](../examples/author/mechanism-trials-3.md)

视杆光转导、心肌钙清除、保卫细胞 ABA 应答、光敏色素和叶黄素循环的对照，检验初态、事件发生前的条件及最近一次刺激如何改变结论。[动物与植物生理机制试写](../examples/author/mechanism-trials-4.md)

植物光保护案例把 18 篇原始研究中的关键对照写成可核查的查询，并用 16 种初态找出两种快速猝灭假说会在哪个条件下给出不同答案。[文献、模型和推理结果](../examples/author/npq-literature/README.md)

ATP 合酶案例把 20 篇结构、单分子和生化研究放入 6 份模型，检查仅凭三个旋转角推断转子齿数时会发生哪些错排，以及测量误差、共同标定和起始相位如何影响辨识。[原始数据、可运行反例与角度界限](../examples/author/rotary-literature/README.md)

## 编写模型

每行一个声明，按顺序引用已有名称，`#` 之后为注释。名称使用英文字母、数字、下划线，首字符为字母或下划线。

| 写法 | 含义 |
| --- | --- |
| `model Kinesin`、`use occupancy` | 声明模型名、载入公共占位模板 |
| `entities Protein = P` | 声明分子实体及其类型组，可直接用作状态槽的所有者 |
| `actors Head = A, B`、`sites Station = S0, S1` | 声明可参与占位的两类实体。使用占位时，每个参与者至多占一个位点，每个位点至多容纳一个参与者 |
| `track MT = S0, S1` | 声明有向站位顺序，每个站位至多属于一条轨道 |
| `static recognizes(Receptor, Ligand)` | 声明只读关系，每个参数位置引用一个类型组，至少需要一个位置 |
| `fact recognizes(R1, L1) & recognizes(R1, L2)` | 登记含具体实体的事实。可分行书写，顺序和重复项不影响模型摘要 |
| `state Form of A = raw, product` | 为固定实体声明枚举槽，第一个值是初值，实体身份贯穿转化 |
| `state Form of Protein = precursor, processed` | 为类型组中每个分子分别保存一个枚举值。用 `is(Form, p, precursor)` 和 `set(Form, p, processed)` 读写当前绑定的成员 |
| `initial bound(A, S0)` | 声明初始占位。省略的接触初始为空 |
| `initial is(Form, product)`、`initial is(Form, P2, processed)` | 覆盖固定槽或单个组成员的初值；其他成员沿用声明的第一个值。同一初态中赋予同一位置两个不同值会报错 |
| `template dock(x: actor, s: site) when detached(x) & vacant(s) -> occupy(x, s)` | 定义可复用的带类型模板，参数类型为 entity、actor、site 或 track |
| `rule attach(x: Head) = dock(x, S0) when is(Form, raw)` | 将模板实例化为规则，叠加可选守卫。规则参数在声明的有限组内绑定 |
| `rule convert when bound(A, S0) & is(Form, raw) -> set(Form, product)` | 直接声明局部守卫和原子效果。多个条件或效果均以 `&` 连接 |
| `query released = is(Form, product) & detached(A) without attach` | 从显式初态询问目标是否可达。干预列表可以混用整条规则、具体规则实例和固定状态槽的进入限制 |
| `query shared(l: Ligand) = recognizes(R1, l) & recognizes(R2, l)` | 查找使全部条件同时成立的一组实体，肯定见证返回变量与实体名 |
| `invariant supported = not (detached(A) & detached(B))` | 声明禁止出现的状态。括号内可写一个条件或多个条件的合取。失败时返回抵达该状态的最短事件序列 |
| `invariant exclusive(a: Complex, b: Complex) = not (a != b & is(Assessment, a, affected) & is(Assessment, b, affected))` | 对所有可达状态和类型组内的所有绑定检查禁态，反例指出具体的两个复合体 |
| `expect reachable two_steps`、`expect unreachable blocked` | 核对已有查询的预期结果，沿用该查询声明的干预 |

固定实体可以拥有多个枚举状态槽。`is` 读取槽值，`set` 更新槽值。规则中的多个效果遵循 MolIR 的同一前态、原子提交语义。[蛋白活化示例](../examples/author/protein-activation.mol)只用一个实体及两个槽表达加工和活化，禁用加工后无法活化。

### 要求同组所有成员满足条件

```mol
rule begin_anaphase when is(Phase, pre_anaphase) & all is(Attachment, Kinetochore, attached) -> set(Phase, anaphase)
```

`all is(字段, 类型组, 枚举值)` 读取该组每个已声明成员的状态。字段须声明在这个类型组上。它可以出现在规则、模板、查询和不变量的条件中。编译时，两个动粒的写法展开为 `is(Attachment, K1, attached) & is(Attachment, K2, attached)`。向类型组增加 K3 时，启动后期的规则也会要求 K3 附着。不可达证明由此仍能指出缺少哪一个动粒的附着。[动粒检查点示例](../examples/author/kinetochore-checkpoint.mol)

### 在规则和查询中读取静态关系

规则、查询和不变量都可以用具体实体名或有类型的变量读取同一张表。编译器按声明顺序检查每个参数的类型。每条事实记录一个完整组合。在当前有限模型中，列出的组合为真，未列出的组合为假。

```mol
static recognizes(Receptor, Ligand)
fact recognizes(R1, L1) & recognizes(R1, L2) & recognizes(R2, L2)
rule activate(r: Receptor, l: Ligand) when recognizes(r, l) & is(Availability, l, present) & is(Activity, r, resting) -> set(Activity, r, active)
query shared_ligand(l: Ligand) = recognizes(R1, l) & recognizes(R2, l)
```

| 示例 | 直接读取事实 | 规则读取事实 | 完整模型包 |
| --- | --- | --- | ---: |
| [受体–配体识别](../examples/author/receptor-ligand.mol) | R1 和 R2 均识别 L2 | 仅 L1 在场，故只有 R1 可被激活 | 530 字节 |
| [复合体–亚基组成](../examples/author/complex-subunit.mol) | C1 和 C2 均含 Shared 亚基 | Alpha 缺失，只能将含 Alpha 的 C1 标为受影响 | 547 字节 |

运行 `python3 engine/molish.py check examples/author/receptor-ligand.mol` 或将文件名换成 `complex-subunit.mol` 即可复核。两个模型分别登记 3 条和 4 条事实，相比保留相同声明和规则的空表，完整包分别增加 15 和 20 字节。模型包在 MolIR 静态事实表中保存事实，在作者名称映射中记录关系编号、谓词名和有序类型组编号。

### 导出带实体名称的静态事实

```sh
bin/molish check examples/author/hydrogen-bonds.mol --static-relation hbond -o bonds.json
bin/molish verify bonds.json --source examples/author/hydrogen-bonds.mol --check-options --static-relation hbond
bin/molish check examples/author/complex-subunit.mol --static-relation has_part -o subunits.json
```

播放器可直接读取 `bonds.json` 顶层的 `staticRelations.hbond`。这个示例用假设的原子对约定第一项为供体、第二项为受体；显示时可用这两个名称查找场景中的原子。

```json
{"staticRelations": {"hbond": [["A_Ser42_OG", "B_Asp87_OD1"], ["A_Tyr55_OH", "B_Glu91_OE2"]]}}
```

每个关系名对应全部已声明事实，每行按关系声明的参数顺序列出实体名，可用于一元、二元和更高元关系。各行按模型中的实体编号排序；已声明的空关系对应 `[]`。重复使用 `--static-relation` 可以选择多张表，每张表在报告顶层只出现一次，所有初态与轨迹共用。只有事实、没有查询的模型也可这样导出。省略该选项时报告中没有 `staticRelations` 字段。随事件改变的关系仍由 `--observe` 逐步读取。

### 找到满足条件的对象

一元关系可以给实体标注固定属性，例如 `static intact(Enzyme)` 和 `fact intact(E1)`。三元关系可以直接记录一个酶、一个底物和一个辅因子共同相容。以下问题在初态有三组匹配。[完整的相容性示例](../examples/author/cofactor-compatibility.mol)

```mol
static fits(Enzyme, Substrate, Cofactor)
fact fits(E1, S1, C1) & fits(E1, S2, C2) & fits(E2, S1, C2)
query combinations(e: Enzyme, s: Substrate, c: Cofactor) = fits(e, s, c)
```

`E1, S1, C2` 的三个两两配对都曾出现在表中，这个三元组本身却没有对应的事实。查询它会得到 `NO`。用 `claim … fact fits(E1, S1, C1)` 可以把来源关联到指定的三元组。

`shared_ligand` 在初态找到 `l=L2`。复合体例子的 `affected_member(c: Complex, s: Subunit)` 经过一次 `flag` 后找到 `c=C1, s=Alpha`。查询沿用规则的参数声明，每个变量在同一目标的各个条件中始终指向同一实体。`a != b` 按实体身份比较，可用于规则守卫、模板、查询和不变量。两个同类型变量可以指向同一实体，需要不同对象时显式写出该条件。

命令行显示首个经证书重放核查的目标绑定，JSON 将其存入 `targetBinding`。不变量失败时可在 `violation.targetBinding` 读取反例对象。目标绑定属于见证终态，事件的 `binding` 属于相应规则的一次执行。接触视图对同一组实体核查保留的占位、轨道及身份条件。变量名和查询均独立于模型包。

用 `--bindings 名称` 列出同一个见证终态内满足所有条件的绑定。可以重复指定查询或不变量名。例如，下面两份列表在同一初态分别得到游离受体 R2、R3 和游离配体 L2、L3。

```sh
python3 engine/molish.py check examples/author/receptor-occupancy.mol --bindings free_receptor --bindings free_ligand
```

JSON 中的 `bindingsAtEnd` 随见证保存。`caseId` 标识初态，`step` 给出终点的事件步数（初态为 0），`stateDigest` 标识该终态的状态内容。`matches` 按参数声明顺序和实体 ID 排列。多个已获见证的初态分别列举，不变量反例也使用这一格式。已验证的闭包没有见证终点。

`--binding-budget N` 设置每份列表最多核查的候选绑定数，默认 1,000。关系索引先筛选候选，`checks` 记录实际核查的数量。候选耗尽时 `complete` 为 `true`，还有候选待查时为 `false`。即使部分列表暂时为空，也可以在 `targetBinding` 中读取证明给出的具名绑定。列举预算独立于可达性搜索，选项只增加报告内容。

求解器按正向关系条件筛选候选绑定。静态表按关系编号建索引，同一查询的各个可达状态共用匹配结果。搜索仍按 MolIR 的顺序和预算计费。`stats.ruleBindingsTested` 和 `stats.targetBindingsTested` 分别记录实际进入规则解释器和目标条件检查的次数。在 32 个受体、32 个配体、只有最后一对可识别的测试中，一步触发信号只需尝试 1 次规则绑定，按规范共计费 1,026 次检查。直接询问哪一对能识别时，只需尝试 1 次目标绑定，共计费 1,024 次。

### 对规则实例做干预，查询缺失的配对

```mol
query block_pair = is(Activity, R1, active) without activate(R1, L1)
query unlisted_present(r: Receptor, l: Ligand) = is(Availability, l, present) & not recognizes(r, l)
```

`without` 中的实体名须按规则参数顺序写全，编译器检查每个位置的类型。可用逗号列出多项干预。带轨道窗口的规则按作者参数匹配具体机器规则和绑定。在受体例子中，仅有 L1 在场时阻断 R1–L1 会使 R1 无法激活。追加 `initial is(Availability, L2, present)` 后，同一干预下 R1 可经 L2 激活。同一个模型的普通查询包为 121 字节，加上 R1–L1 干预后为 127 字节。

`not recognizes(r, l)` 在当前有限关系表中检查这一个配对是否缺失，原模型在初态返回 R2 和 L1。`not` 可用于自定义静态或动态关系以及 `bound`，可写在规则守卫、查询和不变量的条件里。生物学上的反对证据用带来源的 `claim` 表示。

### 禁止进入指定状态

`without entering is(Gate, open)` 拦截所有让 Gate 从其他值变为 open 的步骤。干预沿用查询的初态。如果通道起初已打开，离子仍可通行，通道也可以关闭。关闭后再次打开会被拦截。这种写法适用于单个实体拥有的枚举槽，槽名和值名都在编译时检查。

```mol
query via_voltage = passed(I, C) without open_by_signal
query without_opening = passed(I, C) without entering is(Gate, open)
```

在关闭的初态下，第一条查询得到 `open_by_voltage → transit` 的见证。第二条查询给出不可达推理链。门起初关闭，干预阻止进入开放态，而 `transit(I)` 要产生 `passed(I, C)` 必须满足 `is(Gate, open)`。若直接询问门能否打开，则用一条指向该目标条件的证书即可。[可运行的通道模型](../examples/author/channel-gating.mol)

蛋白加工也可以用同一语法询问 `is(Activity, active) without entering is(Form, processed)`。给模型增加一条从前体到加工态的备用规则后，禁用原来的 `process` 仍可活化蛋白，禁止进入加工态则使活化不可达。[蛋白活化模型](../examples/author/protein-activation.mol)

编译器复用 MolIR 的 `[1, slot, value]` 查询记录。蛋白活化和离子通行的完整查询包分别从 118 增至 122 字节、从 124 增至 128 字节。两例的机制模型均增加 0 字节。接触投影在细模型上核查进入限制，投影后的查询只保留可见接触规则及其绑定上的干预。

### 对照同一目标的干预结果

给先前声明、未加干预的查询加上 `without`，即可复用它的完整目标。比如以下两问都要求货物位于核内且处于游离态。

```mol
query released = located(MatureSREBP2, Nucleoplasm) & none partner(_, MatureSREBP2)
query released_without_GTP = released without entering is(Nucleotide, GTP)
```

引用会继承基线的目标参数、变量名和初态量词。例如 `query each internal(c: Cargo) = is(Location, c, inside)` 的对照可写为 `query restricted = internal without enter(A)`，结果沿用变量 `c`，并检查每个初态。引用行省去参数声明。若显式书写量词，须与基线相同。用 `without` 后的逗号列表添加多项干预。

对模型中的两条查询使用 `--compare BASE INTERVENTION`，可直接读取增加干预条件后的可达性。两条查询使用同一编译模型、同一目标以及相同的初态量词。每个案例按原始 `caseId` 配对。重复使用该选项可一次比较多个干预。

```sh
python3 engine/molish.py check examples/author/channel-gating.mol \
  --compare transported via_voltage --compare transported without_opening
```

从这个模型的关闭初态出发，基线见证为 `open_by_signal → transit`。禁用 `open_by_signal` 后，`open_by_voltage → transit` 仍能到达同一目标。禁止进入开放态后，干预查询返回 `NO`，其原始报告给出了无法通行的推理链。改用已经开放的初态，离子可以直接通过，因而“必须先开门”的结论需带上初态。

在 `-o` 输出的 JSON 中，顶层 `comparisons` 按请求顺序记录两条查询名、新增限制和量词。`verdicts` 的顺序始终是基线、干预。`cases` 中每行给出初态标识、该初态两边的判定及对照结果。用查询名和初态标识可找到原报告中的见证、不可达证明或预算停止原因。对于存在变量的目标，同时查看两边的具名绑定，便能看出干预后是否由另一实体满足目标。有一边的案例尚未核查时，该行保留未决。

比较器核对编译后的目标条件、参数类型与量词，并要求干预查询保留基线限制且至少增加一项编译后的限制。例如基线只禁用一条规则在某个配体上的实例，干预可以禁用整条规则。一次加入多项限制时，`blocked` 表示这些限制共同作用下目标从可达变为不可达。要检验其中某一项的作用，可单独为它声明查询。顶层判定遵循原查询的 `any` 或 `each`，逐初态结论只使用两边在该初态实际核查的结果。

| 对照已有查询 | 同一初态下的结果 | 对照摘要增加 |
| --- | --- | ---: |
| 通道 `transported` 与 `via_voltage` | 禁用信号开门后仍可通行 | 397 B |
| 通道 `transported` 与 `without_opening` | 禁止进入开放态后通行不可达 | 526 B |
| 蛋白 `activation` 与 `without_processing` | 禁用加工后活化不可达 | 512 B |

上述增量按每次只启用一个对照的紧凑 UTF-8 JSON 计算。已有模型、查询和证明 CBOR 增加 0 B，对照复用已核查结果。如果从只有基线查询的蛋白模型开始，另加 `without_processing`，新查询自身需要 121 B 的查询包、180 B 的结果包和 2 次搜索计费检查。使用 `python3 engine/test_author_intervention_reports.py --sizes` 可复测。

每个对照的 `summary` 统计可达性不同、一致和未知的初态，列出已核查的分歧行。对每个分歧行，工具按变化的初态因素寻找一个真实的配对对照，两行只差这个因素，且对照行中两种假说的可达性一致。动态关系以具体关系元组为单位。可根据查询名和 `caseId` 重放原见证或核对不可达证明。相同的可达性可能由不同分子满足，绑定身份仍由逐案结果的 `sameBinding` 给出。

```sh
python3 engine/molish.py check examples/author/npq-literature/synthesis.mol \
  --compare pool_only extra_limit --compare basal basal_extra \
  --compare-when 'is(VDE, functional)'
```

`--compare-when` 接受与 `expect … when initial` 相同的初态条件，并要求在原预算内覆盖匹配案例。上例从 17 个初态中选出 16 个，增强幅度有 1 个分歧，基础幅度有 0 个分歧。额外的 VDE 缺失对照计入 `excluded`。预算未覆盖的匹配案例计入 `unknown`，显式要求覆盖而未完成时 CLI 返回 3。无筛选的 `--compare` 默认总结现有证书，`--all-initials` 可要求完整覆盖。

### 读取和复核不可达推理链

普通 `check` 会打印推理链。下列命令可用同一份输入分别导出推理链和原有状态闭包。

```sh
python3 engine/molish.py check examples/author/channel-gating.mol -o /tmp/channel-chain.json
python3 engine/molish.py check examples/author/channel-gating.mol --closure-only -o /tmp/channel-closure.json
```

JSON 中的 `unreachableChain.steps` 按依赖顺序排列。起点解释某个条件为什么始终为假，后续步骤列出能产生该条件的每一条候选规则。`writers[].blockedBy` 引用此前已核查的步骤（从 0 起算），`arguments` 给出由目标写入确定的实体，`null` 表示覆盖该参数的所有允许取值。多个初态分别核查。用 `engine/molir.py` 中的 `verify_chain(model, query, result, case_id)` 可以从 CBOR 包及初态摘要重建推理。若加入一条真正可达的绕行规则，重新求解就会给出见证。

| 查询 | 原闭包结果包 | 推理链结果包 | 推理链的证明字段 |
| --- | ---: | ---: | ---: |
| 蛋白活化 `without_processed_state` | 181 字节 | 180 字节 | 6 字节 |
| 通道门控 `without_opening` | 179 字节 | 179 字节 | 6 字节 |

结果包按 `resultCbor` 的解码字节数计量，包含摘要和初态。两列使用逐字节相同的模型与查询。固定槽和具体关系事实都可沿规则前提追溯。遇到无法覆盖的备用途径、循环依赖或预算限制时，求解器继续搜索见证或状态闭包。

### 解释多个条件为何无法同时成立

```sh
python3 engine/molish.py check examples/author/nuclear-cargo-import.mol --explain
```

在该模型中，禁止 Ran 进入 GTP 态后，“货物在核内”和“货物游离”各自都可以成立。`released_without_GTP` 的闭包解释列出三种实际可达的组合，分别是初态的胞质游离、装货后的胞质结合和穿孔后的核内结合。两项条件同时为真的组合出现了零次。[核输入示例](../examples/author/nuclear-cargo-import.mol)

当否定结果使用闭包证书、目标包含至少两项不同条件时，`--explain` 从该案例初态按相同干预再次遍历。JSON 的 `closureConditions` 按条件的声明顺序给出真值组合、次数和一个示例。无参数目标按状态计数。带参数目标按“状态、实体绑定”对计数，每一行的全部条件都在同一组绑定上求值。时序目标的状态还包含该查询所跟踪的历史进度。示例的 `step` 是抵达它的最短步数。

`--binding-budget N` 为每个案例的这份解释分别分配最多 N 次转移候选检查和 N 次目标绑定检查，默认各 1,000 次。`complete: false` 表示表格只列出已探索的组合，次数为下界。目标整体不可达的结论由原闭包证书给出。需要为原本使用简短证明的查询生成闭包时，可加 `--closure-only`，受通常的搜索和证书预算约束。

### 跨轨迹检验绑定与干预组合

同一条参数化查询在不同轨迹上可以由不同实体满足。`--bindings` 列出已找到的见证终点上的匹配。`--reachable-bindings` 分别固定候选实体，再从各个初态核查原目标。可以指定要看到的变量，其余变量仍按原查询匹配。例如，下面只按参与交换的两条染色单体分行，每一行的见证仍须同时满足四种单倍型的要求。

```sh
python3 engine/molish.py check examples/author/meiotic-crossover.mol --reachable-bindings tetratype m p
python3 engine/molish.py check examples/author/igf2-h19-imprinting.mol --reachable-bindings both_genes
python3 engine/molish.py check examples/author/aspartate-aminotransferase.mol --reachable-bindings product
```

省略变量名会枚举全部目标参数。每个变量取其声明类型的完整有限域，静态类型内的进一步限制仍由查询核查。比如 H19、Igf2 的两个变量都属于 `Promoter`，各有四个候选，报告覆盖 16 对。YES 的行保留见证及剩余变量的绑定，NO 的行可用该候选的查询包、结果包及初态摘要复核。对不变量执行同一操作，YES 表示找到了违反它的绑定。JSON 顶层 `reachableBindings` 按请求顺序输出。大表因限额未展开的部分以数量表示，均为未决。

若目标可达，`--minimal-blocks` 可以找出在给定规则中必须共同禁用哪些规则才能阻断目标。这里的“最小”指集合中删去任何一项都会恢复可达性，因此一个目标可以有多个大小不同的最小集合。

```sh
python3 engine/molish.py check examples/author/adenylate-buffering.mol --minimal-blocks restored ck ak
python3 engine/molish.py check examples/author/channel-gating.mol --minimal-blocks transported open_by_signal open_by_voltage transit
```

候选写作者规则名。分析继承查询的初态量词以及原有干预。`any` 目标被阻断意味着所有初态均不可达；`each` 目标被阻断意味着至少有一个初态不可达。JSON 顶层 `minimalBlocks` 保留已核查的子集、查询及结果包，可沿恢复某个成员时的证书查到重新可行的轨迹。

`--block-max-size N` 限定要检查的组合大小。`--analysis-budget N` 为每次绑定覆盖或阻断分析分配总额度，默认 100,000，枚举和求解都计入。单个查询仍受 `--max-checks`、`--max-initials` 等限额约束。报告会区分限定范围内已经查全和预算不足；后者使 CLI 返回状态码 3。普通查询、不变量与预期仍独立核查。

### 找出同一目标的替代机制

`--minimal-supports QUERY RULE [RULE ...]` 在每个初态、每个具体目标绑定上，寻找足以达到目标的候选规则组。组内删去任一条规则就会失去可达性。报告列出始终保留的背景规则和原查询的干预。若背景本身足够，最小组为空。候选规则按作者名称选取，组内的一条规则可以执行多次。

```sh
python3 engine/molish.py check examples/author/channel-gating.mol \
  --minimal-supports transported open_by_signal open_by_voltage transit
python3 engine/molish.py check examples/author/sumo-handoff.mol \
  --minimal-supports product_A handoff conjugate --minimal-supports product_B handoff conjugate
```

通道模型得到“信号开门＋通过”和“电压开门＋通过”。SUMO 模型中，A 起初在 E1 上，需要交接和偶联；B 起初就在 Ubc9B 上，仅需偶联。`minimalSupports[].sets` 中的 `sufficient` 和 `withoutMember` 索引到同一分析的 `evaluations`，可取出达到目标的见证，以及删去各成员后的不可达证书。`complete` 表示是否查全。候选组合较多时，可用 `--analysis-budget` 控制开销。

### 提取原见证中的一个事件

```sh
python3 engine/molish.py check examples/author/channel-gating.mol \
  --story signal_after_transit 4 --story signal_after_transit goal
```

原见证的四步分别是电压开门、关门、信号开门、离子通过。选择第 4 步时，原步号 3、4 足以按原分子身份、干预和实际状态增量重放这次通行。选择 `goal` 时，原查询还要求时序，因此完整四步都要保留。步号从 1 开始，`retainedSteps` 始终引用原见证。搜索完成时保证原顺序下保留的步数最少；多条并列解中返回一条。预算不足时可先返回可核查的原前缀或原见证，并标明 `complete: false`。某步能否从其他机制路径绕开，可另用最小充分组分析。

用 `author_story.verify_story(model_bytes, query_bytes, result_bytes, story_bytes)` 独立重放该子序列。证书证明保留步骤足以完成选定事件或目标。搜索最短性的依据是已完成的子序列搜索。

### 沿见证读取具名观测量

```sh
python3 engine/molish.py check examples/author/subunit-readout.mol \
  --observable two_marked tagged s --observable two_marked tagged c
```

`--observable TRACE PATTERN VARIABLE [VARIABLE ...]` 用一个已有的参数化查询定义匹配条件，对所选变量的绑定元组去重，在每个见证步和初态各计一次。`TRACE` 可为查询或不变量的反例。干预随轨迹指定，观测模板可以读取当前状态或已发生的事件。示例里的 `tagged(c,s)` 在同一复合体上依次匹配两份亚基。按亚基 `s` 得 0、1、2，按复合体 `c` 得 0、1、1。枚举额度用完的步记录 `count: null` 和已确认的下限 `atLeast`。没有正见证的初态单独标注。

### 对照跨论文的实体身份

```sh
d=examples/author
python3 engine/molish.py check "$d/subunit-readout.mol" --entity-refs "$d/subunit-human.refs.json" -o /tmp/human.json
python3 engine/molish.py check "$d/subunit-readout.mol" --entity-refs "$d/subunit-bovine.refs.json" -o /tmp/bovine.json
python3 engine/molish.py compare-refs /tmp/human.json /tmp/bovine.json
```

对照文件的 `modelDigest` 绑定实际核查的模型包。每个本地实体可标注 `kind`、`taxon`、数据库 `id` 和可选的 `homologousTo`。两份报告的概念类别、数据库标识、已知物种一致时才列为 `sameConcept`。每个模型中的各份分子实例仍有各自的身份和事件历史。显式同源列入 `declaredHomology`，物种缺失等不确定匹配列入 `unresolvedContext`。`taxon: null` 表示未知，`"independent"` 可用于明确与物种无关的概念。任一方未映射的实体另列于 `unmapped`。外部标识和同源关系由作者声明；比较工具核对模型包、实体名和对照摘要。[人亚基映射](../examples/author/subunit-human.refs.json) · [牛亚基映射](../examples/author/subunit-bovine.refs.json)

### 判断所有运行是否最终达到目标

```sh
python3 engine/molish.py check examples/author/channel-gating.mol \
  --must-reach transported --must-reach guaranteed_without_close --must-reach without_opening
```

`--must-reach` 读取普通查询中的**当前状态目标**和干预，检查从每个显式初态出发的每条极大运行。极大运行可能无限，也可能停在没有后继的死锁。初态已经满足目标即成功。参数化目标在所到状态中存在一个满足条件的绑定即可。分析采用无公平性语义，持续可执行的规则可以被其他事件一直推迟。

上述三问分别得到循环反例、必达证明和死锁反例。循环反例记录可重复的规则序列和循环入口。必达证明列出目标外状态的顺序，验证器检查每个后继都会进入目标或严格降低顺序中的位置，并排除目标外死锁。某初态的反例就能否定全称命题。若尚未找到反例且预算不足，返回 `UNKNOWN`。用 `author_eventual.verify_must_reach_report(model_bytes, analysis)` 可重新核查报告的证明与初态覆盖。[证书规范](../engine/Molish-v1.0-spec.md)

### 用清单重跑一组研究问题

```sh
python3 engine/molish.py study examples/author/mechanism-checks.study.json -o /tmp/molish-study.json
```

版本 1 的 JSON 清单含 `tasks`，每项有唯一 `id`、`model`、可选 `readouts` 和 `entityRefs`。输入以 `{"path":"…","sha256":"…"}` 引用，路径相对清单所在目录。给定摘要时，字节发生变化会指出具体输入。未固定摘要的输入在报告中记录本次的实际 SHA-256。每项 `check` 是普通核查命令的选项字符串数组，`expect` 通过字段名及零基索引指定报告字段和期望值。顶层 `budgets` 可设置 `maxChecks`、`maxInitials`、`bindingBudget`、`analysisBudget`，单个任务可以覆盖。报告列出每项用量上限、实际输入摘要、断言结果和含证书的完整核查报告。

清单中含通道、SUMO、亚基观测、ATP 合酶共享标定及读角阈值五项任务。退出码 0 表示通过，1 表示预期失败，2 表示清单或输入有误，3 表示预算等因素导致未决。低预算产生的 `UNKNOWN` 会一直传到清单结果。清单仅使用本地文件和现有分析命令。[可直接运行的研究清单](../examples/author/mechanism-checks.study.json)

这份清单的 16 条断言全部通过。通道模型仍为 562 B，SUMO 模型仍为 605 B。新亚基示例模型为 451 B。以下按未压缩字节计量，不同列的编码口径分别列出。

| 分析 | 本次输出的体积 |
| --- | --- |
| 两条通道替代机制 | 7 次实际求解，查询与结果 CBOR 共 2,169 B |
| 解释通行事件、解释完整时序目标 | 额外的子序列证书分别为 149 B、151 B |
| 全路径反例或证明 | 循环 100 B，必达 101 B，死锁 95 B，均只计每案结果 CBOR |
| 亚基数与复合体数 | 两项观测共增加紧凑报告 JSON 1,202 B |
| 跨论文实体身份 | 人、牛两个独立映射文件分别为 403 B、327 B |
| 五个任务的清单 | 文件 3,520 B；含所有任务原始查询、结果证书和轨迹的完整报告，以紧凑 UTF-8 JSON 编码为 465,182 B |

### 按当前状态统计不同成员

```mol
invariant balanced = not (count(x: Chromatid where is(Distal, x, B)) != 2)
query full_templates(t: Template) = count(d: Dimer where loaded(d, t)) >= 2
```

`count` 遍历声明类型的成员，计算当前状态下满足括号内条件的不同实体数。局部变量只在括号内可见；例如 `d` 每个实体至多计一次，外层查询的 `t` 始终指同一条 DNA。可按状态字段或类型化关系筛选，使用 `==`、`!=`、`<`、`<=`、`>`、`>=` 与非负整数阈值比较。它用于查询和不变量。要取出具体二聚体，可直接查询 `loaded(a, t) & loaded(b, t) & a != b`；要统计轨迹上某个事件出现的次数，使用 `occurs`。[四分体模型](../examples/author/meiotic-crossover.mol) · [核小体模型](../examples/author/nucleosome-assembly.mol)

如果每条规则只读取和改变同一类型中一个成员的一元属性，普通状态查询可在搜索时合并可交换的成员。比如 32 份前体独立加工时，询问“能否全部加工”只需访问 33 个状态。见证仍列出每一步加工的具体蛋白。查询或 `without` 点名的成员保留身份，静态属性或初始状态不同的成员也分别处理。报告中的 `stats.equivalentSuccessorsSkipped` 记录搜索中跳过等价后继的次数。需要核查不可达时，求解器仍须给出原模型可验证的证明；预算用尽时报告 `UNKNOWN`。

若成员各自经过多步加工，求解器可先找出每个成员达标需要的最少步骤，优先选取所需步骤较少的成员。若成员通过占用独立资源直接达标，求解器可先选取互不争位的绑定。两种情况都返回原模型能逐步重放的具名事件，沿用原 `count` 查询。

对于要求至少若干个成员满足条件的普通状态查询，求解器还可以逐个证明某些成员无法计入。例如，若 32 个载体中只有规则 `deliver(c)` 能令 `c` 进入交付态，且 C32 初始未交付，以下查询的上限是 31。

```mol
query all_blocked = count(c: Carrier where is(Phase, c, delivered)) == 32 without deliver(C32)
```

返回 `NO` 时，报告的 `countBound` 给出原查询条件、总人数、可证上限、排除的成员及各自的原因。这个上限可以高于实际可达到的最大值。阈值调到 31 或更低后，求解器仍须找到见证或给出其他不可达证明。此方法适用于 `==`、`>=`、`>`，也可核查成员被排除所依赖的多步前提。新证书使用结果案例类型 7；早期验证器可用同一模型在预算内生成的 `--closure-only` 结果复核。

有些模型中，每个成员都能单独满足条件，同时满足的人数却受共享资源限制。例如，32 个受体争用两个配体，仍可直接按受体查询。

```mol
query three = count(r: Receptor where is(Occupancy, r, occupied)) >= 3
```

若已声明 `dynamic pair(Receptor, Ligand) key(2)`，每个配体同时至多对应一个受体。核查器先确认初态中每个已占用受体都有配对，再逐条核对规则是否保持这一条件。因此两个配体至多支持两个已占用受体。报告的 `capacityBound` 给出占用标记、配对关系、资源所在列以及可证上限。将关系写为 `pair(Ligand, Receptor) key(1)` 也适用。若解离规则释放配体后保留占用标记，这份证明就会失效，求解器继续寻找实际见证。

相容条件还可以给出比资源总数更紧的上限。例如 L1、L2 可以结合任意受体，L3、L4 都只能结合 R1。只要每条结合规则都要求 `fits(r, l)`，同时占用的受体最多有三个，因为每个允许配对都涉及 R1、L1、L2 之一。报告的 `capacityBound.staticCover` 会列出静态关系名、成员所在列，以及覆盖这些配对的成员和资源。增加 `fits(R2, L4)` 后，四对就可能同时结合。

### 动态关系、唯一性和证据

```mol
dynamic member(Subunit, Complex) key(1)
initial member(Alpha, C1)
rule release(s: Subunit, c: Complex) when member(s, c) -> remove member(s, c)
rule recruit(s: Subunit, c: Complex) when compatible(s, c) & not member(s, c) -> add member(s, c)
```

动态关系可声明一个或多个类型位置。省略键时允许任意合法元组。键位置从 1 开始编号，`key(1)` 表示同一亚基同时至多属于一个复合体，`key(1,2)` 声明组合键，也可写多个 `key(...)`。初态和每一步提交后的整个状态都要满足键约束。同一步中的增删原子提交。经核查的帧在 `relations` 中按名称给出当前元组。[可逆组装示例](../examples/author/reversible-assembly.mol)

可以用这个键查询哪个亚基处于游离状态。

```mol
query free_subunit(s: Subunit) = none member(s, _)
```

`none` 在当前状态查找匹配该键的元组，匹配数为零时条件成立。所有具名位置必须恰好组成一个已声明的键，其他位置用 `_` 表示。规则守卫、查询和不变量共用该语法。在组装示例的初态，Alpha 在 C1 上，因而 `not member(Alpha, C2)` 成立，`none member(Alpha, _)` 为假。游离查询返回 Beta。对于两端各有一个键的结合关系，`none binds(r, _)` 和 `none binds(_, l)` 分别检查受体和配体是否游离。[受体占位示例](../examples/author/receptor-occupancy.mol)

```mol
source Notes = human "Molish examples" "assembly notes" "1" "urn:molish:example:notes"
claim Notes assumption supports fact compatible(Alpha, C2)
claim Notes assumption supports rule release
```

`source` 声明来源类别（`literature`、`database`、`ai`、`human`），随后依次给出提供者、记录名、版本和定位符。可追加 `sha256` 和 64 位十六进制内容摘要，用于核对另行提供的原文。编译过程仅读取本地声明。每条 `claim` 选择证据类别（`assumption`、`observation`、`literature`）、立场（`supports`、`opposes`、`mentions`）及目标（`fact`、`rule`、`entity`）。指向事实的断言与机制中的事实表独立。规则下的支持证据关联到其各个编译实例。JSON 的 `sources` 和 `claims` 可按来源名关联，包括对同一目标的不同立场。组装示例使用虚构的教学来源，两个来源、三条断言使模型包从 526 字节增至 718 字节。

### 从唯一键解释互斥

```mol
invariant unique_complex(s: Subunit, a: Complex, b: Complex) = not (member(s, a) & member(s, b) & a != b)
```

在组装模型中，`member` 的 `key(1)` 要求同一个亚基至多对应一个复合体。两个成员条件共享亚基 `s`，第三个条件要求复合体不同，所以禁止状态不可达，`invariant` 返回 `PASS`。若去掉 `a != b`，在初态把 `a` 和 `b` 都绑定到 C1 即得到反例。若放宽唯一性约束，同一个 Alpha 经一次 `recruit` 可同时属于 C1 和 C2。修改模型移除键时，配套的游离查询可用 `not member(s, C1) & not member(s, C2)` 表达。

普通 `check` 也会识别 `binds(r, l) & none binds(r, _)` 在受体键上的已占与空闲冲突。组合键要求所有键位置的常量或变量逐项一致。JSON 的 `keyConflict` 给出关系名、从 1 起算的 `keyPositions`、被引用的条件原文和从 0 起算的 `conditionIndices`。用 `verify_key_conflict(model, query, result, case_id)` 可以从绑定的 CBOR 包独立复核。

| 禁止状态或查询 | 闭包搜索 | 键冲突证书的完整结果包 |
| --- | --- | ---: |
| 底物和抑制剂占据同一活性位点 | 229 字节 | 181 字节 |
| 同一亚基属于两个不同复合体 | 237 字节 | 181 字节 |
| 同一受体既有配体又空闲 | 281 字节 | 180 字节 |
| 上一问扩大到 32 个受体和 32 个配体 | 达到 100,000 次检查，结论为 `UNKNOWN` | 181 字节 |

每行两种模式的模型和查询字节相同。仅证明字段占 3 字节，需引用 `!=` 的复合体例子占 4 字节。四例各计 1 次结构检查。

### 证据在哪些初态适用

一条 `claim` 可以用 `when is(...)` 声明适用条件。条件读取固定实体上的 `readonly` 枚举槽。每个初态可以指定不同的值，规则可以读取它，编译器会拒绝在规则或模板中向它写值。

```mol
state Medium of Sample readonly = neutral, acidic
initial case is(Medium, neutral)
initial case is(Medium, acidic)
claim Notes assumption supports fact compatible(Alpha, C2) when is(Medium, neutral)
claim Review assumption opposes fact compatible(Alpha, C2) when is(Medium, acidic)
claim Notes assumption supports rule release
```

条件可以附在指向事实、规则或实体的断言上。多个等值条件用 `&` 连接，须在同一初态同时成立。省略 `when` 的断言适用于每个初态。来源仍可对同一条件下的同一事实持不同立场。规则是否能发生由它自己的守卫决定。

```sh
python3 engine/molish.py check examples/author/assembly-context.mol --explain
```

两个初态都能经 `release`、`recruit` 完成转移。中性条件下，招募步骤引用 Notes 对相容性的支持。酸性条件下，该步骤引用 Review 的反对。两条路径都引用 Notes 对释放规则的无条件支持。这个带两个初态的模型为 832 字节，删除两条 `claim` 的条件后为 813 字节。[带条件证据的完整示例](../examples/author/assembly-context.mol)

JSON 顶层的 `claims` 保留所有具名来源的记录，带条件的行在 `when` 中列出槽名和取值。对带条件断言的模型，`--explain` 在每个已重放的见证中给出初态的 `claimContext` 及 `applicableClaimIds`。这些 ID 与同一案例在任一步的知识图谱快照一致，也包含编译器生成的规则假设。事件和终点条件只引用当前案例中适用的具名记录。

### 给查询附上有对照的实验读数

`check --readouts FILE` 可选加载 UTF-8 JSON 证据文件。顶层包含 `version: 1`、与 `.mol` 一致的 `model` 名以及 `readouts` 数组。每条读数有唯一 `id`、已声明的 `source`、`figure`（图或实验位置）、`query`、`whenInitial`（样本组）、`reference`（对照组）、`readout`（实际测量量）、`window` 和 `outcome`。可选的 `values` 提供有限数值 `sample`、`reference`，`unit` 记录观测单位。文件与普通模型包可以分别传送。[可直接使用的 JSON](../examples/author/npq-literature/psbs.readouts.json)

样本与模型内对照分别用初态条件或 `"all"` 选取。初态条件支持只读计数器，如 `Dose == 3`。模型内对照写作 `{"whenInitial":"Dose == 2"}`，模型外对照写作 `{"external":"同一论文中的野生型对照"}`。带参数的查询还需在样本及模型内对照各写一个完整具名绑定，如 `"binding":{"s":"L09npq1"}`；若读数指整个组，写 `"binding":"all"`。完整绑定检查实体类型，记录实测对象并不要求该对象在模型中满足查询。每条读数返回匹配的 `caseIds`，即使模型在该处只有未决结果，实测记录仍可独立阅读。

测得的方向可用 `higher`、`lower`、`similar`、`different`。论文明确未测写 `notMeasured`，未报告该结果写 `notReported`。后两者不能附上测量数值。程序按所引位置保留作者录入的方向，对显著性和等效性不做统计推断。

```sh
python3 engine/molish.py check examples/author/npq-literature/psbs.mol \
  --readouts examples/author/npq-literature/psbs.readouts.json
```

### 用实测值生成模型初态

v1.0 读数文件使用 `version: 1`。需要将实测数值用作规则或查询输入时，可以声明 `inputs`。在 `readouts` 中给每个原始读数一个稳定的 `id`，填写出处、单位 `unit` 和参照系 `frame`。单项实测值使用 `outcome: "measured"` 和 `values.sample`。在 `inputs` 中声明从哪个端点取值、在哪些初态写入哪个只读计数器。例如，下面一项以同一参照系中的两个角位置计算相对角，把度换算为十分之一度。

```json
{"counter":"AngleC","whenInitial":"all","take":"C.sample","minus":"A.sample","unit":"degree","frame":"Fo_subunit_a_with_A_zero","targetUnit":"tenth_degree","scale":"10"}
```

换算遵循 `(take − minus) × scale`。直接读数可以省略 `minus`。两端须符合声明的单位和参照系，结果必须恰好落在目标计数器的整数格点和范围内。单位名、参照系和不同单位间的换算比例由作者给定，工具按标识及精确有理数核对。多个派生输入可引用同一端点。依赖外部标定的读数用 `via` 指向该标定的端点。撤回一项来源时可以定位受影响的输入。重新拟合参数和估计误差相关性需要额外数据。

```sh
d=examples/author/rotary-literature
python3 engine/molish.py check "$d/prior.mol" --readouts "$d/prior.readouts.json" \
  --withdraw-source Kubo2023 measured_register -o /tmp/register.json
python3 engine/molish.py compile "$d/prior.mol" --readouts "$d/prior.readouts.json" -o /tmp/register.cbor
```

`check` 和 `compile` 采用同一组有效初态。核查报告的 `modelCbor` 就是第二条命令写出的模型包。`quantitativeInputs` 记录原始及生效模型摘要、初态对应关系和数值来源。撤回时若结论依赖这些输入，报告会列出 `affectedInputs` 并标记 `requires-reassessment`。原查询证书仍可对其记录的数值重放。[PS3 定量读数](../examples/author/rotary-literature/prior.readouts.json)

### 查询第一次可达的容差

`--threshold ZERO_QUERY ONE_TICK_QUERY MAX_TICKS [STEP]` 指定第 0 格、第 1 格的两个普通查询，以及搜索的最大格数。两个查询必须使用相同参数、初态量词和干预，只有当前态数值不等式的常数可沿放宽条件的方向变化。工具根据两条查询的差逐格定义同一族目标，再用二分搜索定位首次可达的格点。可选的正有理数 `STEP` 将整数格换算为显示单位，如每格 `1/1820` 度。规则和初态在搜索期间固定。

JSON 的 `thresholds` 给出格数、换算值和相邻证书。若首次可达格数大于零，`boundaries.upperYes` 是该格的可达见证，`boundaries.lowerNo` 证明前一格不可达。第 0 格即可达时只需上界证书。若整个指定范围均不可达，报告附最大格的证明。若预算先耗尽，报告返回已确认的界和 `undetermined`。这项分析可以复用于剂量、拷贝数、浓度差或仪器容差。格点之间的连续结论需要另给数学依据。

### 对齐起点未知的周期观测

`--align-cycle LEFT RIGHT` 在同一初态下比较两条已经核查过的见证。默认比较事件发生顺序及其绑定实体，两条事件轨迹都须回到各自的起始生物状态。`--cycle-bindings x y z` 则用两个查询中三个同类型的具名绑定组成有序词，适合结构快照等静态读出。缺省允许循环平移，保留作者给定的旋向。已知绝对起点时可用 `--cycle-anchor I J`，位置从 1 计，相位偏移从 0 计。默认比较等长的完整周期，用 `--cycle-length K` 则比较连续 K 项。超过一圈时按所给词循环取值。

对齐结果回指原查询和初态。任何一个初态有匹配就能报告 `YES`。缺少两条可用的见证、事件轨迹尚未闭合、预算不足以排除匹配时，该初态报告 `UNKNOWN`。完整搜索得到的 `NO` 只涵盖选中的两条观测。模型中其他可能的轨迹、真实过程是否按该周期重复，须分别核查。阈值分析和周期分析均接受 `--analysis-budget`，不完整的分析返回退出码 3。[ATP 合酶案例与复现命令](../examples/author/rotary-literature/README.md)

### 撤去一项来源后还剩哪些依据

```sh
python3 engine/molish.py check examples/author/npq-literature/light-history.mol \
  --withdraw-source Kappel2025 different_history_responses
```

对于正向静态事实的合取，工具从适用于各初态的支持性 `claim` 分别建立撤回前、撤回后的事实表，重新求解同一目标，包括可能的替代实体绑定。目标可以带实体不等或只读状态与计数条件。输出 `sourceWithdrawals` 中的 `formalVerdict` 保留原模型判定。`match` 表示能在该证据表中拼出一组前提，`no-match` 表示表中无匹配，`undetermined` 表示核查未完成。每个匹配给出具名来源、显式假设或作者直接声明的前提，`opposes` 与 `mentions` 不计作支持。报告的 `views` 含可独立核查的模型、查询、结果 CBOR。可用 `--analysis-budget` 限制此次分析。

对于涉及机制或时序的查询，工具沿每个已重放的正见证检查实际用到的规则和正向静态条件，列出哪一步失去文献支持、哪些来源仍在。这个模式的 `scope` 为 `verified-witnesses`，用于解释已有路径。换条路径是否仍有证据，需要另行核查。时序过滤的匹配步号可回溯到原见证。若同时加载读数文件，报告也列出撤回的实验读数，以及同一查询、绑定、案例、模型内对照、观测量、单位和窗口下，哪些剩余记录报告了相同方向。外部对照保留为论文内描述。

同一定位符或可识别的 DOI、PMID 对应的来源一起撤回。相同实验以不同标识重复发表时，可在读数文件顶层声明 `"sourceGroups":[["Primary","Reanalysis"]]`，名称对应模型已有的来源。也可只提供组表。不同记录代表独立实验，需要作者核查其出处。

### 阅读一步的依据

```sh
python3 engine/molish.py check examples/author/reversible-assembly.mol --explain
```

在 `transfer` 的第 2 步，`not member(Alpha, C2)` 从初态就已成立。第 1 步释放 Alpha 改变的是 `member` 的唯一键，因此第 2 步才可以把 Alpha 加入 C2。招募条件 `compatible(Alpha, C2)` 旁列出 Notes 的支持和 Review 的反对。两条记录都指向这一个配对。

加上 `-o report.json` 可以读取结构化解释。每个已重放事件的 `explanation` 给出代入实体的条件、作者为该规则声明的来源，以及发生变化的唯一键。键的 `before` 和 `after` 是该键对应的完整元组，空缺为 `null`。同一步替换伙伴会直接显示两个元组。`previousChangeStep` 指向该键上一次变化，`0` 表示初态。关系条件的 `sinceStep` 表示该条件在本条轨迹上从哪一步起持续成立。事实来源的立场始终针对具名的正元组，包括在检查 `not` 时显示的记录。

`goalConditions` 列出见证终点满足的条件，也适用于初态就成立的查询和不变量的反例。多初态分别解释已有见证。不可达查询给出经核查的关系键冲突、必要条件、推理链或状态闭包。解释生成于回放之后，模型、查询和证明的 CBOR 字节均与普通 `check` 一致。

枚举条件的 `sinceStep` 表示当前值在这条见证上从哪一步起持续成立。初态记作 0。再次写入相同值会保留原步号，离开某个值再回来则记录重新进入的步号。按成员声明的状态为每个分子分别记录。事件前提读取事件发生前的状态，终点条件读取最后一步之后的状态。要检验其他路径是否也需要这一步，可另用 `without` 查询。

计数比较的 `sinceStep` 跟踪整个条件持续为真的起点。比如某个分子数从初态起依次为 1、2、3、1、2，条件“分子数 ≥ 2”在第 1 步起成立，第 2 步仍指向第 1 步，最后再度满足时指向第 4 步。对于 `Free >= Cost` 或 `Free + Incorporated >= 2 * Cost` 等比较，按一次事件提交后的两边数值判定。每个初态独立计算。

用 `python3 engine/molish.py check examples/author/resource-pool.mol --explain` 可查看两个初态的资源转移。两条见证里的 `Free >= Cost` 都从第 0 步起持续成立，终点的 `Incorporated == 2` 分别从第 1 或第 2 步起成立。整个资源池解释报告按紧凑 UTF-8 JSON 计算增加 126 B，普通 `check` 的输出逐字节相同。

### 按生物事实观察见证

`--observe` 在已核查的见证上选取事实，显示每次实际变化及其在原轨迹中的步号。下面的两组观察共用一次求解。

```sh
python3 engine/molish.py check examples/author/competitive-inhibition.mol \
  --observe recovery bound --observe recovery bound Form --explain -o enzyme.json
```

只观察占位时，可以看到第 1 步抑制剂解离、第 2 步底物结合、第 4 步产物释放。加入 `Form` 后，还能看到第 3 步催化使已结合底物从 `raw` 变为 `product`。第 4 步的 `is(Form, product)` 前提带有 `sinceStep: 3`。

每个 `--observe TARGET NAME ...` 生成一个视图。`TARGET` 可以是查询名，也可以是需要查看反例的不变量名。`NAME` 接受内置占位 `bound`、自定义动态关系、固定状态槽、按成员声明的枚举状态或有界计数。按成员状态会指出发生变化的具体实体。可用 `relation:`、`state:`、`field:`、`counter:` 消除名称歧义，例如 `relation:bound`。静态事实的依据可通过 `--explain` 查看。

JSON 在有见证的结果行保存 `observations`。每个视图的 `selectors` 标出所选事实，`initial` 给出这些事实的初态，`steps` 只列实际改变其值的事件。每个事件有从 1 起算的原始 `step`、规则名和 `changes`，参数化规则还给出按作者参数名记录的 `binding`。`changes` 的 `before` 和 `after` 分别表示该步前后的值，关系的 `arguments` 标出具体元组。初态已达目标时，视图带有初态和空的 `steps`。

多初态报告将视图放在各自已经回放的见证下。不可达案例和预算耗尽且没有见证的案例不生成观察视图。观察结果描述当前见证；需要对接触粗模型进行独立验证时，用已有的 `--contacts` 获取投影证书。两种读取方式可以同时启用。

下表按紧凑 UTF-8 JSON 的实际字节计算。两列观察开销分别相对普通 `check`，每次只启用该列的一个视图。最后一列仅统计在既有 `--explain` 报告中补上枚举状态来源步号的开销。

| 模型与查询 | 单项观察的原始步号 | 该视图增加 | 加入状态后的原始步号 | 该视图增加 | 枚举 `sinceStep` 增加 |
| --- | --- | ---: | --- | ---: | ---: |
| 32 站驱动蛋白 `two_steps` | `bound` → 1、3、4、6 | 840 B | 加 `Phosphate` → 1 至 6 | 1,298 B | 56 B |
| 竞争性抑制 `recovery` | `bound` → 1、2、4 | 526 B | 加 `Form` → 1 至 4 | 681 B | 56 B |
| 通道门控 `transported` | `passed` → 2 | 233 B | 加 `Gate` → 1、2 | 389 B | 56 B |

用 `python3 engine/test_author_trace_views.py --sizes` 可复测。三例的模型、查询及原始证明 CBOR 均逐字节相同，增量为 0 B。

### 有界计数和多个初态

```mol
counter Free of Pool unit molecule max 2
counter Incorporated of Pool unit molecule max 2
initial case Free = 1 & Incorporated = 1
initial case Free = 2 & Incorporated = 0
rule incorporate when Free >= 1 -> decrease Free by 1 & increase Incorporated by 1
query any some_full = Free == 2
query each all_full = Free == 2
invariant conserved = not (Free + Incorporated != 2)
```

计数器取非负整数，默认初值为 0，单位和上界由声明确定。可在 `max` 后的数值后追加 `readonly`。守卫支持 `== != < <= > >=`，数值表达式支持同单位计数器求和、非负整数常量和正整数系数（如 `2 * Free`）。字面量沿用相邻计数器或写入目标的单位。越界会阻止整个事件，跨单位表达式和写入只读计数器会在编译时报错。帧在 `counts` 中保存各计数值。[资源池示例](../examples/author/resource-pool.mol)

每一行 `initial case` 表示一个完整的备选初态。所有备选继承普通 `initial`，可覆盖固定槽、分组状态和计数初值，并补充动态事实。`initial case default` 单独纳入公共初态。重复状态去重。默认的 `query any` 问至少一个初态能否达到目标，`query each` 问每个初态是否都各有一条可达路径。两者都允许每个初态有自己的目标绑定。不变量会在所有初态上寻找反例。

如果要比较每个初态，运行 `python3 -B engine/molish.py check examples/author/iron-response-elements.mol --all-initials`。`any` 和 `each` 的含义保持原样，求解器在总体结论已经确定后继续核查其余初态。JSON 的 `initialCases` 提供初态帧，`cases` 按相同的 `caseId` 给出结论，`usage.caseBytes` 是该案例在结果包中所占的字节数。各初态共享一次查询的预算。达到限额时，未决行标为 `UNKNOWN`，`coverageStop` 说明覆盖为何结束。全案模式有未决行时 CLI 返回 3，有已失败的断言时优先返回 1。

多初态报告在 `initialCases` 中列出初态。在各查询的 `cases` 中按 `caseId` 保存已核查的见证或不可达证书，`allInitialsProved` 标记覆盖情况。例如 `each` 遇到一个不可达初态即可返回 `NO`。默认允许检查全部已声明初态，状态数、候选检查和证书字节预算在初态间共享。`--max-initials N` 可限制初态数。预算耗尽且已有证书不足以判定时，报告保留已完成案例并返回 `UNKNOWN`。接触视图绑定到具体见证及其初态。

初态或具体规则使用占位时，编译器生成单容量占位关系，并要求至少一个 actor 和一个 site。`use occupancy` 导入 `bind` 和 `release` 模板；当这两类参与者都已声明时，它也可显式声明一个初始为空的占位关系。查询和不变量只读取机制已有的关系。追加问题后，`compile` 仍生成相同的模型字节；`check` 遇到问题引用未声明的占位关系时会指出该问题的名称。`next(track, from, to)` 可独立用于有序位置。

### 按初态核查查询预期

```mol
expect reachable cleared when initial ATP == 1
expect reachable cleared when initial ATP == 0 & is(Drive, outward_Ca)
expect unreachable cleared when initial ATP == 0 & is(Drive, balanced)
```

每行先在原始初态上判断条件，再逐案核查已有查询。心肌模型里，初始 1 ATP、驱动力平衡时，SERCA 可以耗尽 ATP 并清除胞质钙。初始 ATP 已经为零且驱动力也平衡时，释放后的钙无法清除。这两种初态不能用终点的 `ATP == 0` 区分。[心肌钙清除示例](../examples/author/ventricular-calcium-clearance.mol)

同一个查询可以同时有普通预期和多条初态预期。筛选条件使用具体实体和当前状态条件，可以用 `&` 连接。匹配多案时，每个匹配案例都须符合预期。零匹配会报告 FAIL；已有反证时报告 FAIL；其余情况下只要还有匹配案例未核查，报告 UNKNOWN。JSON 的 `scopedExpectations` 用 `caseId` 指回该查询的逐案结果。相关查询自动在共享预算内继续覆盖所需案例，`--all-initials` 仍可要求列出全部初态。

### 查询事件次数与先后顺序

```mol
query initiated = occurs fire >= 1
query without_loading = initiated without load_mcm
invariant at_most_once = not (occurs fire >= 2)
```

`occurs 规则 比较符 N` 计算从本案例初态到当前步为止，该规则在这条路径上实际执行的次数。初态次数为 0。支持 `==`、`!=`、`<`、`<=`、`>` 和 `>=`。阈值 N 是无符号 32 位整数。对于需要区分 N 和 N+1 的比较，N+1 也须在该范围内。直接写规则名会计入其所有实例。`occurs attach(K1) >= 2` 只数动粒 K1 的附着事件。括号中的每个位置可填写具体实体，也可引用查询或不变量中声明的相应类型变量。同一查询绑定贯穿事件序列和终点条件。通过模型检查的重复执行即使产生相同生物状态，也分别计次。[复制起点许可示例](../examples/author/replication-origin-licensing.mol)

```mol
query both_steps = sequence branch then ligate & linkage(Exon1O3, Exon2P5)
invariant ordered = not (sequence ligate then branch)
```

`sequence A then B` 要求在两个严格递增的步号上依次匹配 A、B，中间允许其他事件。可以继续写 `then C`，也可以重复同一规则。例如 `sequence attach(K1) then attach(K1)` 需要两次不同的附着事件。序列匹配后，这项历史条件持续成立。用 `&` 连上的状态条件在见证终点检查，因此 `both_steps` 同时要求指定顺序和外显子连接。[前体 mRNA 剪接示例](../examples/author/pre-mrna-splicing.mol)

`query` 问有没有一条有限路径满足这些条件。`query each` 要求每个初态各有一条这样的路径。`invariant … = not (…)` 在所有初态和允许路径上寻找有限反例，例如同一起点第二次启动。如果预算用尽，结论可以是 `UNKNOWN`。对于“所有运行最终都到达释放态”，给当前状态目标加上 [`--must-reach`](#判断所有运行是否最终达到目标)，还会检查永久循环和死锁。

时序条件只在查询和不变量中使用，所需的有界历史随查询构建。生物规则和模型包沿用原来的编码。肯定结果重放事件，否定结果核查包含历史进度的闭包。`--explain` 在肯定见证的 `goalConditions` 中给出匹配步号 `matchingSteps`、条件持续为真的起点 `sinceStep`，对次数条件还给出实际 `count`。

```mol
query paired(s: Modifier, e: CarrierSite) = is_e2(e) & sequence handoff(s, e) then conjugate(s, e)
query rebound(p: Client) = occurs engage(p) >= 2
query rebound_without_UGGT = rebound without reglucosylate
```

第一行要求同一份 SUMO 和同一份 Ubc9 参与两步。后两行比较同一份底物在允许或禁止重新葡糖化时能否进入两轮。对于符合条件的规则，默认求解器还可以为关注的对象单独构造闭包。核查器从原模型检查省略其他对象的动作是否有效，再核查保留下来的每个对象；JSON 的 `localProof` 记录对象、目标绑定和所用局部状态数。`--closure-only` 可用相同模型、查询和预算对照完整状态搜索。[SUMO 交接](../examples/author/sumo-handoff.mol) · [钙联蛋白循环](../examples/author/calnexin-cycle.mol)

### 检查事件前态与最近一次指定事件

```mol
query early_close = occurs close when (cGMP >= 1) >= 1
query relaxed_synthesis(p: Pigment) = occurs de_az(p) when (is(Acidity, relaxed)) >= 1
invariant latest_far_red = not (latest(red, far_red) == far_red & is(Form, Pfr))
```

`occurs … when (…)` 在每次匹配事件真正执行前检查括号中的条件。第一行能找到“cGMP 还处于中档时就关闭”的错误，同时允许通道在后续恢复阶段暂时保持关闭。可在括号内使用多个以 `&` 连接的状态条件，以及由这次事件绑定的查询参数。六种计数比较与 `occurs` 相同。用 `--explain` 查看 `matchingSteps` 和 `preStateSteps`：事件编号从 1 开始，它的前态帧编号比它小 1，初态帧编号为 0。[视杆模型](../examples/author/rod-phototransduction.mol) · [叶黄素循环](../examples/author/xanthophyll-cycle.mol)

`latest(red, far_red) == far_red` 表示最近一次红或远红脉冲是远红光。无关事件保留这一结论。`== none` 表示该集合尚未命中任何事件。选择器也可带实体参数，如 `latest(open(p), close(p)) == open(p)`；各选择器须绑定同一组查询变量。同一个最近事件若兼属多个选择器，它对应的各项都成立。核查器按具体查询建立历史，完整的反例仍是原模型的事件。[光敏色素模型](../examples/author/phytochrome-pulses.mol) · [通道门控模型](../examples/author/channel-gating.mol)

### 线性守恒证明

`invariant conserved = not (Mono + 2 * Dimer != 32)` 要求按单体折算的总数始终为 32。默认 `check` 从每个初态读出等式两边的值，再核对每条规则的更新。结合规则消耗 2 个单体、产生 1 个二聚体，总数变化为 −2 + 2 × 1 = 0。解离规则的变化为 +2 − 2 × 1 = 0。资源池中的转移量由计数器 `Cost` 给出，同一前态上的 −Cost 和 +Cost 也能抵消。

```sh
python3 engine/molish.py check examples/author/dimerization.mol --explain
python3 engine/molish.py check examples/author/compartment-transfer.mol --closure-only
```

| 模型 | 默认预算下的闭包搜索 | 线性守恒证明的完整结果包 |
| --- | --- | ---: |
| [资源池](../examples/author/resource-pool.mol)，2 个初态 | 共 5 个状态，221 字节 | 186 字节 |
| [可逆二聚](../examples/author/dimerization.mol)，32 个单体 | 17 个状态，283 字节 | 176 字节 |
| [四区室转运](../examples/author/compartment-transfer.mol)，32 个分子 | 达到 1,024 个状态，返回 `UNKNOWN` | 178 字节 |

两种模式生成的模型与查询逐字节相同。每个初态的证明字段引用查询中的不等条件，以上各例的索引占 1 字节。JSON 的 `conservation` 给出等式、单位、初态两边的共同值和每条规则的 `ruleDeltas`。其中 `factor × amount` 是该次计数更新对“左边减右边”的贡献。报告从已核查的模型和查询重建这些项。独立调用 `verify_conservation(model, query, result, case_id)` 可以复核该初态的证明。

若有规则的变化量无法恒等抵消，求解器继续按预算查找见证或闭包。把二聚模型的 `decrease Mono by 2` 改成 `decrease Mono by 1`，第一次 `join` 就使折算总数从 32 变为 33。对于这样的单条等式，`conservationViolation` 记录轨迹中首次违反等式的步数、规则和前后两侧的值。若初态已违反，步数为 0。

## 名称、证书与模型摘要

编译器将名称映射以确定性 CBOR 内嵌在模型封包的来源记录中，使用已有的内容锁绑定其 SHA-256。模型、查询和结果沿用现有的摘要绑定。用 `symbols` 读取已导出的模型包时会核对内容锁，并输出 `modelDigest`、`symbolsDigest` 和解码后的映射。实体编号与实体名称已保存在包内 MolIR 的实体表中。

映射包括类型组、固定槽的有序值名、分组状态的值名及关系编号、作者规则及其参数名。每条作者规则列出对应的机器规则 ID；遇到轨道展开，也记录如何从机器绑定重建作者参数。有序值名决定机器码的含义，对调名称会改变摘要。初值只属于机制数据，单独改变初值会改变模型摘要并保留名称映射摘要。查询、注释和场景均不写入映射。规则声明了未使用的参数时，`check` 会在诊断中标出它。

## 同一条规则作用于 32 个蛋白

[32 个蛋白的加工模型](../examples/author/protein-processing-32.mol)只声明一次 `Form` 和一条 `process(p: Protein)`。每个非默认枚举值用一个按实体类型约束的一元关系表示。写入新值时，只更新对应成员的标记，并同时清除它的其他值。默认状态无需为每个分子存一条初始事实。

```sh
python3 engine/molish.py check examples/author/protein-processing-32.mol
```

查询 `last_only` 得到一步见证，绑定为 P32，另外 31 个分子在该见证中仍为前体。测试还逐一检查了 32 种首次绑定、随后可选的全部绑定，以及按正序和逆序加工全部成员。实测完整模型包 **644 字节**，其中内层 MolIR 包为 **402 字节**。同版本编译器若为每个分子各写一个固定槽（FormP1 等）和一条规则（processP1 等），对应的完整包为 **4,010 字节**。两种完整包都包含名称映射，查询、证明报告和动画均单独计量。

同一模型中的 `blocked_one` 只禁用 `process(P32)`。初态下 P32 是前体，剩余规则绑定都只能加工其他蛋白，因此 `is(Form, P32, processed)` 始终无法成立。结果在 `unwrittenCondition` 中给出查询条件的索引和原文。查询 `other` 在相同干预下得到加工 P1 的一步见证。

| 蛋白数 | 默认 `check` | `--closure-only` |
|---|---|---|
| 8 | `NO`，完整结果包 173 字节 | `NO`，128 个状态，完整结果包 2,479 字节 |
| 32 | `NO`，完整结果包 173 字节 | `UNKNOWN`，达到 1,024 个状态的预算 |

两个紧凑结果各计入 1 个初态、1 个状态和 1 次搜索检查。验证器会独立读取模型中的规则效果和查询干预。增加一条能加工 P32 的备用规则后，同一查询返回该规则的一步见证。查询中的必要条件也可以是指定的受体–配体配对。若存在可能产生该事实的规则，求解器会检查其必要前提能否形成不可达推理链，并可继续按预算搜索见证或闭包。

## 选择轨迹视图

普通 `check` 返回完整见证。分析接触变化时，在命令行用 `--contacts QUERY` 指定查询，多个查询可重复传入该选项。

```sh
python3 engine/molish.py check examples/author/competitive-inhibition.mol --contacts recovery -o /tmp/enzyme.json
```

完整的 `recovery` 见证包含催化事件，目标要求产物已形成且已游离。附加视图的 `goal.retained` 列出保留的游离条件，`goal.omitted` 列出只在完整查询中核查的产物状态条件。未获肯定见证的查询保留原判定。请求接触视图需要模型存在占位关系，且目标至少有一个在该视图中可见的条件。

轨道场景格式 `molish-track-scene/1` 默认对 `motion.query` 请求经过核查的接触视图，对应 `"trace": "contacts"`。也可以在 `motion` 中设置 `"trace": "full"`，直接使用完整见证；轨道动作仍要求释放和落位成对。普通示意场景使用完整轨迹，场景可通过实体名绑定形状和状态外观。

## 32 站轨道上的验收

在仓库根目录执行。构建命令用 `--model` 为原场景指定本次模型，生成可离线打开的页面。

```sh
python3 engine/molish.py check examples/author/kinesin-32.mol --contacts two_steps -o /tmp/kinesin-32.json
node replay/build.mjs /tmp/Kinesin-32.html examples/transport/kinesin.scene.json --model examples/author/kinesin-32.mol
```

[32 站模型](../examples/author/kinesin-32.mol)在每次抬头时通过 `also set(Phosphate, retained)` 同步设置循环标记，随后显式执行一次 Pi 释放才能落位。这个先后次序是验收模型的教学假设。禁用释放后，闭包只有初态和第一次抬头后的状态。

固定轨道的相邻条件在编译时沿轨道展开。32 站对应 30 个连续三站窗口和 31 对相邻站。每个窗口保留头部参数和占位守卫。求解时通过当前占位事实绑定参数，按原顺序检查剩余候选。`without` 会禁用作者规则的全部窗口。标准 MolIR 仍对编译后模型的候选绑定和目标绑定计费，包括可跳过的候选。报告中的 `stats.checks` 是预算用量，`ruleBindingsTested` 是实际交给规则解释器的绑定数。

| 检查 | 默认预算下的结果 |
| --- | --- |
| 前两步 | 1,370 次计费检查得到 6 个事件，终点为 HeadA@S2、HeadB@S3 |
| 接触视图 | 粗层验证器执行 4 个抬头／落位事件，核对每个隐藏事件前后的全部接触，以及终点目标 |
| 双头至少有一头支撑 | 在含化学状态的细模型上核查 91 个状态的闭包，`supported` 通过 |
| 删除 `lift` 的 `bound(support, b)` | 先后抬起 HeadA、HeadB，第二次抬头后接触集合为空 |

JSON 的 `queries.two_steps` 保留全部细事件和帧，`projection` 保存粗层模型、查询、结果、种类 6 投影证书和从零起算的 `fineEventIndices`。该接触视图覆盖一条见证。若查询未获肯定见证，就没有可播放的投影。连续播放在这两步之后按场景配置平移重复。

`invariant` 在所有合法初态的不可达证书都通过核查后返回 `PASS`。`check` 在断言失败时退出码为 1，输入错误为 2，只有预算不足的未决断言时为 3。使用 `-o` 可在断言失败或未决时保留报告。只声明普通查询时，可在 JSON 中读取各查询的三值结论。

## 两个示例的结果

酶模型从抑制剂已占据活性位点开始。一次抑制剂解离、底物结合、原位转化和产物释放构成恢复见证。模型中的同一底物实体保留身份并改变形态。禁用催化后仍允许底物结合。

驱动蛋白模型从 A 头占据 S0、B 头占据 S1 开始。后头释放的条件包括前方有支撑头和可用落点，游离头只能在支撑头前方相邻的空站位结合。两条带参数规则可反复执行。轨道末端限定模型范围。动画中的抛物线抬升和播放时长是教学插值。

| 模型 | 查询 | 核查结果 |
| --- | --- | --- |
| 酶 | 起始抑制后能否释放产物 | YES，4 个事件 |
| 酶 | 两种配体能否同时占位 | NO，`bound` 的位点键只允许一个配体 |
| 酶 | 禁止抑制剂解离后底物能否结合 | NO，闭包含 1 个状态 |
| 酶 | 禁用催化后能否形成产物 | NO，没有允许的规则能将 Form 设为 product |
| 驱动蛋白 | 能否从 A@S0、B@S1 到达 A@S2、B@S3 | YES，释放、落位各执行两次 |
| 驱动蛋白 | 禁用落位后能否到达末站 | NO，没有允许的规则能建立 `bound(HeadB, S3)` |
| 驱动蛋白 | 两个头能否同时失去接触 | NO，闭包含 5 个状态 |
| 驱动蛋白 | B 头能否退至 S0 | NO，没有落位规则能建立 `bound(HeadB, S0)` |

### 第二个例子的复用量

| 度量 | 后头释放 lift | 前方落位 land | 合计 |
| --- | --- | --- | --- |
| 公共模板贡献的守卫与效果 | 1 项守卫、1 项效果 | 2 项守卫、1 项效果 | 5 项 |
| 为步进增加的守卫 | 支撑头占位、两次有向相邻、目标为空 | 支撑头占位、一次有向相邻 | 6 项 |
| 新写的状态更新 | 0 | 0 | 0 |

两条步进规则分别调用与酶模型相同的 `release` 和 `bind`，占位变更和位点容量检查共用一个实现。按展开后守卫与效果的条目数计，复用 5/11。按执行事件计，4/4 个事件由这两条模板派生规则生成。同一个 Three.js 播放器消费两种见证，第二个例子的新增专用动画代码为 0 行。各作品仍需提供自己的站位坐标、几何、配色和事件说明。该数字覆盖这两部示意作品，完整 Molstage 作品中的复杂网格与镜头另需实测。

回归测试还将轨道延长至 S4，原规则能产生第三步。另一个变体移除释放时的支撑头占位条件，查询会给出连续两次释放导致双头脱离的反例。

## 离线三维重放

从仓库根目录执行。依赖版本锁定在 replay/package-lock.json 中。

```sh
cd replay
npm ci
npm run build -- /tmp/Molish-Author-Replay.html
```

直接在浏览器打开生成的 HTML。构建时重新求解并核查每个查询，然后嵌入 Three.js、场景、证书与帧。浏览器按见证插值。对于不可达结果，界面显示初态、禁用规则，以及冲突的关系键、无法成立的必要条件、规则依赖链或已核查的闭包大小。渲染器使用 WebGL 2。

每个同名 `.scene.json` 为 `.mol` 提供呈现绑定。`sites` 给出世界坐标，`actors` 的 `home` 定义游离位置，`lift` 定义相对上一个接触点的抬升。`stateLooks` 可按已核查的槽值切换外观。更换场景坐标不会改变模型和证书。可将成对的场景与源码放进 examples/author，也可以在输出文件名后显式指定一个或多个场景路径。

[共同规则库](lib/occupancy.mol) · [酶模型](../examples/author/competitive-inhibition.mol) · [驱动蛋白模型](../examples/author/kinesin.mol) · [共享播放器](../replay/player.js) · [回归测试](../engine/test_author.py)

## 用场景配置独立还原驱动蛋白步进

[连续运输场景](../examples/transport/kinesin.scene.json) 与[驱动蛋白作者模型](../examples/author/kinesin.mol) 可直接构建包含几何、自由相机和连续播放控件的独立页面。在仓库根目录执行：

```sh
node replay/build.mjs /tmp/Kinesin.html examples/transport/kinesin.scene.json
```

格式 `molish-track-scene/1` 适用于沿直轨重复转运的已核查见证。`model` 是相对场景文件的 .mol 路径。`motion` 选择查询，将站位映射到轨道坐标，并声明局部姿态、相位和不同条件下各相位的时长。`camera.views` 指定跟随目标的偏移、观察方向和距离。`layers` 支持绑定到实体、马达中心或世界坐标的形状组合、重复阵列、路径和柔性连接。`particles` 声明周期内的进入、跟随、脱离和显隐。`surfaces` 只保存静态顶点和索引。所有相位、材料和镜头均通过数据绑定，构建器检查应用模块清单。
