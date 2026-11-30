# Molish 作者语言

用名称声明实体、位点、局部规则和可达性查询。编译器生成标准 Molish 0.4 模型包，其中嵌入 0.3 MolIR。肯定结果可重放每一步事件和增量。对否定结果，`verify_key_conflict` 检查查询条件是否在同一关系键上冲突，`verify_unwritten` 检查目标条件是否缺少允许的写入，`verify_chain` 沿规则前提核查下游目标为何不可达，`verify_conservation` 核查规则是否保持计数等式，`verify_closure` 核查包含初态、排除目标且对后继封闭的状态集合。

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
| [受体–配体识别](../examples/author/receptor-ligand.mol) | R1 和 R2 均识别 L2 | 仅 L1 在场，故只有 R1 可被激活 | 543 字节 |
| [复合体–亚基组成](../examples/author/complex-subunit.mol) | C1 和 C2 均含 Shared 亚基 | Alpha 缺失，只能将含 Alpha 的 C1 标为受影响 | 560 字节 |

运行 `python3 engine/molish.py check examples/author/receptor-ligand.mol` 或将文件名换成 `complex-subunit.mol` 即可复核。两个模型分别登记 3 条和 4 条事实，相比保留相同声明和规则的空表，完整包分别增加 15 和 20 字节。事实只存入 MolIR 的静态事实表。带静态关系的模型使用第 2 版作者名称映射，记录关系编号、谓词名和有序类型组编号。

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

### 读取和复核不可达推理链

普通 `check` 会打印推理链。下列命令可用同一份输入分别导出推理链和原有状态闭包。

```sh
python3 engine/molish.py check examples/author/channel-gating.mol -o /tmp/channel-chain.json
python3 engine/molish.py check examples/author/channel-gating.mol --closure-only -o /tmp/channel-closure.json
```

JSON 中的 `unreachableChain.steps` 按依赖顺序排列。起点解释某个条件为什么始终为假，后续步骤列出能产生该条件的每一条候选规则。`writers[].blockedBy` 引用此前已核查的步骤（从 0 起算），`arguments` 给出由目标写入确定的实体，`null` 表示覆盖该参数的所有允许取值。多个初态分别核查。用 `engine/molish04.py` 中的 `verify_chain(model, query, result, case_id)` 可以从 CBOR 包及初态摘要重建推理。若加入一条真正可达的绕行规则，重新求解就会给出见证。

| 查询 | 原闭包结果包 | 推理链结果包 | 推理链的证明字段 |
| --- | ---: | ---: | ---: |
| 蛋白活化 `without_processed_state` | 181 字节 | 180 字节 | 6 字节 |
| 通道门控 `without_opening` | 179 字节 | 179 字节 | 6 字节 |

结果包按 `resultCbor` 的解码字节数计量，包含摘要和初态。两列使用逐字节相同的模型与查询。固定槽和具体关系事实都可沿规则前提追溯。遇到无法覆盖的备用途径、循环依赖或预算限制时，求解器继续搜索见证或状态闭包。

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

### 阅读一步的依据

```sh
python3 engine/molish.py check examples/author/reversible-assembly.mol --explain
```

在 `transfer` 的第 2 步，`not member(Alpha, C2)` 从初态就已成立。第 1 步释放 Alpha 改变的是 `member` 的唯一键，因此第 2 步才可以把 Alpha 加入 C2。招募条件 `compatible(Alpha, C2)` 旁列出 Notes 的支持和 Review 的反对。两条记录都指向这一个配对。

加上 `-o report.json` 可以读取结构化解释。每个已重放事件的 `explanation` 给出代入实体的条件、作者为该规则声明的来源，以及发生变化的唯一键。键的 `before` 和 `after` 是该键对应的完整元组，空缺为 `null`。同一步替换伙伴会直接显示两个元组。`previousChangeStep` 指向该键上一次变化，`0` 表示初态。关系条件的 `sinceStep` 表示该条件在本条轨迹上从哪一步起持续成立。事实来源的立场始终针对具名的正元组，包括在检查 `not` 时显示的记录。

`goalConditions` 列出见证终点满足的条件，也适用于初态就成立的查询和不变量的反例。多初态分别解释已有见证。不可达查询给出经核查的关系键冲突、必要条件、推理链或状态闭包。解释生成于回放之后，模型、查询和证明的 CBOR 字节均与普通 `check` 一致。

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

多初态报告在 `initialCases` 中列出初态。在各查询的 `cases` 中按 `caseId` 保存已核查的见证或不可达证书，`allInitialsProved` 标记覆盖情况。例如 `each` 遇到一个不可达初态即可返回 `NO`。默认允许检查全部已声明初态，状态数、候选检查和证书字节预算在初态间共享。`--max-initials N` 可限制初态数。预算耗尽且已有证书不足以判定时，报告保留已完成案例并返回 `UNKNOWN`。接触视图绑定到具体见证及其初态。

初态或具体规则使用占位时，编译器生成单容量占位关系，并要求至少一个 actor 和一个 site。`use occupancy` 导入 `bind` 和 `release` 模板；当这两类参与者都已声明时，它也可显式声明一个初始为空的占位关系。查询和不变量只读取机制已有的关系。追加问题后，`compile` 仍生成相同的模型字节；`check` 遇到问题引用未声明的占位关系时会指出该问题的名称。`next(track, from, to)` 可独立用于有序位置。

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

编译器将名称映射以确定性 CBOR 内嵌在 Molish 0.4 的来源记录中，使用已有的内容锁绑定其 SHA-256。模型、查询和结果沿用现有的摘要绑定。用 `symbols` 读取已导出的模型包时会核对内容锁，并输出 `modelDigest`、`symbolsDigest` 和解码后的映射。实体编号与实体名称已保存在包内 MolIR 的实体表中。旧包和证书仍可用原模型核查；要核对作者枚举名称需从原 `.mol` 重新编译。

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

普通 `check` 返回完整见证。分析接触变化时，在命令行用 `--contacts QUERY` 指定查询，多个查询可重复传入该选项。迁移旧模型时，删除源文件中的 `project QUERY onto contacts` 行。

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
