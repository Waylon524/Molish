# Molish 作者语言

用名称声明实体、位点、局部规则和可达性查询。编译器生成标准 Molish 0.4 模型包，其中嵌入 0.3 MolIR。查询使用有限状态搜索。肯定结果调用现有 `get_case` 重放事件和增量，否定结果调用 `verify_closure` 核查包含初态、排除目标且对后继封闭的状态集合。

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
| `static recognizes(Receptor, Ligand)` | 声明只读的有向二元关系，两个位置依次引用已声明的类型组 |
| `fact recognizes(R1, L1) & recognizes(R1, L2)` | 登记具体实体配对。可分行书写，顺序和重复项不影响模型摘要 |
| `state Form of A = raw, product` | 为固定实体声明枚举槽，第一个值是初值，实体身份贯穿转化 |
| `state Form of Protein = precursor, processed` | 为类型组中每个分子分别保存一个枚举值。用 `is(Form, p, precursor)` 和 `set(Form, p, processed)` 读写当前绑定的成员 |
| `initial bound(A, S0)` | 声明初始占位。省略的接触初始为空 |
| `initial is(Form, product)`、`initial is(Form, P2, processed)` | 覆盖固定槽或单个组成员的初值；其他成员沿用声明的第一个值。同一初态中赋予同一位置两个不同值会报错 |
| `template dock(x: actor, s: site) when detached(x) & vacant(s) -> occupy(x, s)` | 定义可复用的带类型模板，参数类型为 entity、actor、site 或 track |
| `rule attach(x: Head) = dock(x, S0) when is(Form, raw)` | 将模板实例化为规则，叠加可选守卫。规则参数在声明的有限组内绑定 |
| `rule convert when bound(A, S0) & is(Form, raw) -> set(Form, product)` | 直接声明局部守卫和原子效果。多个条件或效果均以 `&` 连接 |
| `query released = is(Form, product) & detached(A) without attach` | 从显式初态询问目标是否可达。干预列表可以混用整条规则和具体实例 |
| `query shared(l: Ligand) = recognizes(R1, l) & recognizes(R2, l)` | 查找使全部条件同时成立的一组实体，肯定见证返回变量与实体名 |
| `invariant supported = not (detached(A) & detached(B))` | 声明禁止出现的状态。括号内可写一个条件或多个条件的合取。失败时返回抵达该状态的最短事件序列 |
| `invariant exclusive(a: Complex, b: Complex) = not (a != b & is(Assessment, a, affected) & is(Assessment, b, affected))` | 对所有可达状态和类型组内的所有绑定检查禁态，反例指出具体的两个复合体 |
| `expect reachable two_steps`、`expect unreachable blocked` | 核对已有查询的预期结果，沿用该查询声明的干预 |

固定实体可以拥有多个枚举状态槽。`is` 读取槽值，`set` 更新槽值。规则中的多个效果遵循 MolIR 的同一前态、原子提交语义。[蛋白活化示例](../examples/author/protein-activation.mol)只用一个实体及两个槽表达加工和活化，禁用加工后无法活化。

### 在规则和查询中读取静态关系

规则、查询和不变量都可以用具体实体名或有类型的变量读取同一张表。编译器按声明顺序检查两个位置的类型组。在当前有限模型中，列出的配对始终为真，未列出的配对始终为假。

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

`shared_ligand` 在初态找到 `l=L2`。复合体例子的 `affected_member(c: Complex, s: Subunit)` 经过一次 `flag` 后找到 `c=C1, s=Alpha`。查询沿用规则的参数声明，每个变量在同一目标的各个条件中始终指向同一实体。`a != b` 按实体身份比较，可用于规则守卫、模板、查询和不变量。两个同类型变量可以指向同一实体，需要不同对象时显式写出该条件。

命令行显示首个经证书重放核查的目标绑定，JSON 将其存入 `targetBinding`。不变量失败时可在 `violation.targetBinding` 读取反例对象。目标绑定属于见证终态，事件的 `binding` 属于相应规则的一次执行。接触视图对同一组实体核查保留的占位、轨道及身份条件。变量名和查询均独立于模型包。

求解器按正向关系条件筛选候选绑定。静态表按关系编号建索引，同一查询的各个可达状态共用匹配结果。搜索仍按 MolIR 的顺序和预算计费。`stats.ruleBindingsTested` 和 `stats.targetBindingsTested` 分别记录实际进入规则解释器和目标条件检查的次数。在 32 个受体、32 个配体、只有最后一对可识别的测试中，一步触发信号只需尝试 1 次规则绑定，按规范共计费 1,026 次检查。直接询问哪一对能识别时，只需尝试 1 次目标绑定，共计费 1,024 次。

### 对规则实例做干预，查询缺失的配对

```mol
query block_pair = is(Activity, R1, active) without activate(R1, L1)
query unlisted_present(r: Receptor, l: Ligand) = is(Availability, l, present) & not recognizes(r, l)
```

`without` 中的实体名须按规则参数顺序写全，编译器检查每个位置的类型。可用逗号列出多项干预。带轨道窗口的规则按作者参数匹配具体机器规则和绑定。在受体例子中，仅有 L1 在场时阻断 R1–L1 会使 R1 无法激活。追加 `initial is(Availability, L2, present)` 后，同一干预下 R1 可经 L2 激活。同一个模型的普通查询包为 121 字节，加上 R1–L1 干预后为 127 字节。

`not recognizes(r, l)` 在当前有限关系表中检查这一个配对是否缺失，原模型在初态返回 R2 和 L1。`not` 可用于自定义静态或动态关系以及 `bound`，可写在规则守卫、查询和不变量的条件里。生物学上的反对证据用带来源的 `claim` 表示。

### 动态关系、唯一性和证据

```mol
dynamic member(Subunit, Complex) key(1)
initial member(Alpha, C1)
rule release(s: Subunit, c: Complex) when member(s, c) -> remove member(s, c)
rule recruit(s: Subunit, c: Complex) when compatible(s, c) & not member(s, c) -> add member(s, c)
```

动态关系可声明一个或多个类型位置。省略键时允许任意合法元组。键位置从 1 开始编号，`key(1)` 表示同一亚基同时至多属于一个复合体，`key(1,2)` 声明组合键，也可写多个 `key(...)`。初态和每一步提交后的整个状态都要满足键约束。同一步中的增删原子提交。经核查的帧在 `relations` 中按名称给出当前元组。[可逆组装示例](../examples/author/reversible-assembly.mol)

```mol
source Notes = human "Molish examples" "assembly notes" "1" "urn:molish:example:notes"
claim Notes assumption supports fact compatible(Alpha, C2)
claim Notes assumption supports rule release
```

`source` 声明来源类别（`literature`、`database`、`ai`、`human`），随后依次给出提供者、记录名、版本和定位符。可追加 `sha256` 和 64 位十六进制内容摘要，用于核对另行提供的原文。编译过程仅读取本地声明。每条 `claim` 选择证据类别（`assumption`、`observation`、`literature`）、立场（`supports`、`opposes`、`mentions`）及目标（`fact`、`rule`、`entity`）。指向事实的断言与机制中的事实表独立。规则下的支持证据关联到其各个编译实例。JSON 的 `sources` 和 `claims` 可按来源名关联，包括对同一目标的不同立场。组装示例使用虚构的教学来源，两个来源、三条断言使模型包从 526 字节增至 718 字节。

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

多初态报告在 `initialCases` 中列出初态。在各查询的 `cases` 中按 `caseId` 保存已核查的见证或闭包，`allInitialsProved` 标记覆盖情况。例如 `each` 遇到一个不可达初态即可返回 `NO`。默认允许检查全部已声明初态，状态数、候选检查和证书字节预算在初态间共享。`--max-initials N` 可限制初态数。预算耗尽且已有证书不足以判定时，报告保留已完成案例并返回 `UNKNOWN`。接触视图绑定到具体见证及其初态。

初态或具体规则使用占位时，编译器生成单容量占位关系，并要求至少一个 actor 和一个 site。`use occupancy` 导入 `bind` 和 `release` 模板；当这两类参与者都已声明时，它也可显式声明一个初始为空的占位关系。查询和不变量只读取机制已有的关系。追加问题后，`compile` 仍生成相同的模型字节；`check` 遇到问题引用未声明的占位关系时会指出该问题的名称。`next(track, from, to)` 可独立用于有序位置。

## 名称、证书与模型摘要

编译器将名称映射以确定性 CBOR 内嵌在 Molish 0.4 的来源记录中，使用已有的内容锁绑定其 SHA-256。模型、查询和结果沿用现有的摘要绑定。用 `symbols` 读取已导出的模型包时会核对内容锁，并输出 `modelDigest`、`symbolsDigest` 和解码后的映射。实体编号与实体名称已保存在包内 MolIR 的实体表中。旧包和证书仍可用原模型核查；要核对作者枚举名称需从原 `.mol` 重新编译。

映射包括类型组、固定槽的有序值名、分组状态的值名及关系编号、作者规则及其参数名。每条作者规则列出对应的机器规则 ID；遇到轨道展开，也记录如何从机器绑定重建作者参数。有序值名决定机器码的含义，对调名称会改变摘要。初值只属于机制数据，单独改变初值会改变模型摘要并保留名称映射摘要。查询、注释和场景均不写入映射。规则声明了未使用的参数时，`check` 会在诊断中标出它。

## 同一条规则作用于 32 个蛋白

[32 个蛋白的加工模型](../examples/author/protein-processing-32.mol)只声明一次 `Form` 和一条 `process(p: Protein)`。每个非默认枚举值用一个按实体类型约束的一元关系表示。写入新值时，只更新对应成员的标记，并同时清除它的其他值。默认状态无需为每个分子存一条初始事实。

```sh
python3 engine/molish.py check examples/author/protein-processing-32.mol
```

查询 `last_only` 得到一步见证，绑定为 P32，另外 31 个分子在该见证中仍为前体。测试还逐一检查了 32 种首次绑定、随后可选的全部绑定，以及按正序和逆序加工全部成员。实测完整模型包 **644 字节**，其中内层 MolIR 包为 **402 字节**。同版本编译器若为每个分子各写一个固定槽（FormP1 等）和一条规则（processP1 等），对应的完整包为 **4,010 字节**。两种完整包都包含名称映射，查询、证明报告和动画均单独计量。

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

`invariant` 只有在禁止状态不可达且闭包验证通过时才返回 `PASS`。`check` 在断言失败时退出码为 1，输入错误为 2，只有预算不足的未决断言时为 3。使用 `-o` 可在断言失败或未决时保留报告。只声明普通查询时，可在 JSON 中读取各查询的三值结论。

## 两个示例的结果

酶模型从抑制剂已占据活性位点开始。一次抑制剂解离、底物结合、原位转化和产物释放构成恢复见证。模型中的同一底物实体保留身份并改变形态。禁用催化后仍允许底物结合。

驱动蛋白模型从 A 头占据 S0、B 头占据 S1 开始。后头释放的条件包括前方有支撑头和可用落点，游离头只能在支撑头前方相邻的空站位结合。两条带参数规则可反复执行。轨道末端限定模型范围。动画中的抛物线抬升和播放时长是教学插值。

| 模型 | 查询 | 核查结果 |
| --- | --- | --- |
| 酶 | 起始抑制后能否释放产物 | YES，4 个事件 |
| 酶 | 两种配体能否同时占位 | NO，闭包含 6 个状态 |
| 酶 | 禁止抑制剂解离后底物能否结合 | NO，闭包含 1 个状态 |
| 酶 | 禁用催化后能否形成产物 | NO，闭包含 3 个状态 |
| 驱动蛋白 | 能否从 A@S0、B@S1 到达 A@S2、B@S3 | YES，释放、落位各执行两次 |
| 驱动蛋白 | 禁用落位后能否到达末站 | NO，闭包含 2 个状态 |
| 驱动蛋白 | 两个头能否同时失去接触 | NO，闭包含 5 个状态 |
| 驱动蛋白 | B 头能否退至 S0 | NO，闭包含 5 个状态 |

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

直接在浏览器打开生成的 HTML。构建时重新求解并核查每个查询，然后嵌入 Three.js、场景、证书与帧。浏览器按见证插值。对于不可达结果，界面显示初态、禁用规则与核查过的闭包大小。渲染器使用 WebGL 2。

每个同名 `.scene.json` 为 `.mol` 提供呈现绑定。`sites` 给出世界坐标，`actors` 的 `home` 定义游离位置，`lift` 定义相对上一个接触点的抬升。`stateLooks` 可按已核查的槽值切换外观。更换场景坐标不会改变模型和证书。可将成对的场景与源码放进 examples/author，也可以在输出文件名后显式指定一个或多个场景路径。

[共同规则库](lib/occupancy.mol) · [酶模型](../examples/author/competitive-inhibition.mol) · [驱动蛋白模型](../examples/author/kinesin.mol) · [共享播放器](../replay/player.js) · [回归测试](../engine/test_author.py)

## 用场景配置独立还原驱动蛋白步进

[连续运输场景](../examples/transport/kinesin.scene.json) 与[驱动蛋白作者模型](../examples/author/kinesin.mol) 可直接构建包含几何、自由相机和连续播放控件的独立页面。在仓库根目录执行：

```sh
node replay/build.mjs /tmp/Kinesin.html examples/transport/kinesin.scene.json
```

格式 `molish-track-scene/1` 适用于沿直轨重复转运的已核查见证。`model` 是相对场景文件的 .mol 路径。`motion` 选择查询，将站位映射到轨道坐标，并声明局部姿态、相位和不同条件下各相位的时长。`camera.views` 指定跟随目标的偏移、观察方向和距离。`layers` 支持绑定到实体、马达中心或世界坐标的形状组合、重复阵列、路径和柔性连接。`particles` 声明周期内的进入、跟随、脱离和显隐。`surfaces` 只保存静态顶点和索引。所有相位、材料和镜头均通过数据绑定，构建器检查应用模块清单。
