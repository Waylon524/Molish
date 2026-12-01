# 五个新机制里的分子身份、数量与实验条件

五个模型都使用现行作者语法，共有 30 条查询预期和 9 条不变量。下表的大小是独立模型的 CBOR 字节数，查询、证书和解释另计。两个故意扰乱身份的例子表明，一条序列可以顺利重放，但作者问的可能是另一条生物学命题。

| 模型 | 大小 | 经核查的见证或对照 |
| --- | ---: | --- |
| [核小体装配](nucleosome-assembly.mol) | 423 B | 两条 DNA 各自从一个已沉积的 (H3–H4)₂ 四聚体出发，共享两份 H2A–H2B 二聚体。让 D1 只能加到 A、D2 只能加到 B，两次沉积仍可达；同一条 DNA 上聚齐两个不同二聚体则不可达。 |
| [SUMO 共价交接](sumo-handoff.mol) | 605 B | A 初始在 E1 上，B 已在另一份 Ubc9 上。模型允许 A 完成交接、B 完成对 RanGAP1 的缀合，构成一个两步的全局有序见证。B 自己在模型开始后依次完成这两件事则不可达。 |
| [钙联蛋白折叠质控](calnexin-cycle.mol) | 687 B | 允许 UGGT 重新葡糖化时，P1 在第 1、4 步各进入一轮。禁用 UGGT 后，两份客户各进一轮仍可达，P1 进入两轮则不可达。一次进入代表一轮糖链加工，模型合并了同一条未修剪糖链上的瞬时重结合。 |
| [钠钾泵](sodium-potassium-pump.mol) | 1,023 B | 每轮用 4 个离散事件表示转运，8 步完成两轮。禁止装载外侧 K⁺ 后，Na⁺ 仍能在第 2 步送出，泵不能完成一轮复位。初态只提供两轮所需的底物和 ATP，省略电压、速率与反向循环。 |
| [铁响应元件](iron-response-elements.mol) | 770 B | 低铁快照中 IRP 占据两个调控区，铁蛋白翻译起始及 TfR1 mRNA 快速降解均不可达。高铁双游离快照中，两件事分别可在 1 步后发生。第三个初态单独保留 TfR1 位点的保护，用于区分两条规则。 |

核小体模型取自 NAP1 体外装配实验。由于基准只有两份二聚体，`loaded` 只需保证一份二聚体至多在一条模板上。将池增至三份而沿用原关系，三份都能落在 A 上。为模板声明两个位置后，用 `loaded(Dimer, Template, Face) key(1) key(2,3)` 就能禁止第三份沉积。这组扩池对照的模型包是 430 B 与 495 B。[核小体逐步装配实验](https://doi.org/10.1074/jbc.M511619200)

SUMO 模型从活化完成后开始，仅追踪两次共价转移。钙联蛋白模型区分糖链状态和底物折叠状态，UGGT 可以给已修剪、仍未正确折叠的客户重新加上葡萄糖。[SUMO 的 E1→E2 转移](https://pubmed.ncbi.nlm.nih.gov/10187858/) · [RanGAP1 缀合实验](https://pubmed.ncbi.nlm.nih.gov/9920803/) · [钙联蛋白与糖链识别](https://pubmed.ncbi.nlm.nih.gov/9019402/) · [UGGT 识别局部错误折叠](https://pubmed.ncbi.nlm.nih.gov/10742170/)

泵模型采用正向循环每消耗 1 份 ATP、排出 3 Na⁺、输入 2 K⁺ 的化学计量。铁响应模型分别描述铁蛋白 5′ IRE 对起始的影响和 TfR1 3′ 区域对快速降解的影响。[钠钾泵计量实验](https://pmc.ncbi.nlm.nih.gov/articles/PMC1365482/) · [钠结合态结构](https://pubmed.ncbi.nlm.nih.gov/24089211/) · [铁蛋白翻译起始实验](https://pubmed.ncbi.nlm.nih.gov/8070415/) · [TfR1 mRNA 周转实验](https://pubmed.ncbi.nlm.nih.gov/2583116/)

## 用同一组实体绑定核查整个事件序列

状态查询可以写 `loaded(a, t) & loaded(b, t) & a != b`，保证两份不同二聚体在同一模板上。时序条件也可以引用查询的类型变量。下面这条查询用同一对 SUMO 和 Ubc9 重放交接及缀合，并在终态检查受体类型。

```mol
query paired(s: Modifier, e: CarrierSite) = is_e2(e) & sequence handoff(s, e) then conjugate(s, e)
```

基线返回 `s=SumoA, e=Ubc9A`，匹配步号为 1、2。禁用 `conjugate(SumoA, Ubc9A), conjugate(SumoA, Ubc9B)` 后，同绑定查询返回 `NO`（查询 114 B、结果 194 B），而全局顺序仍返回 `YES`，因为第 2 步由 B/Ubc9B 完成。四份具体基线查询的源码、查询包、结果包合计分别为 320、332、712 B；一条参数化查询为 99 B 源码（含换行）、102 B 查询、141 B 结果。前者分别报告所有配对，后者证明存在一对并给出见证。两者的模型包均为 605 B。

同一个绑定也适用于 `occurs engage(p) >= 2`。若机制允许解离后重新沉积，两次事件仍可能来自同一份二聚体。作者应分别表达事件次数与终态的不同成员数。

## 禁用 UGGT 后，哪一份底物能再次进入

表中每格依次为结论、核查状态数及完整结果包字节。固定对象为 P1；变量查询问是否存在能进入两轮的底物，`NO` 须覆盖全部候选。两种搜索共用同一查询和默认预算；固定对象的查询包为 79 B，变量查询为 83 B。

| 客户数 | 模型包 | 固定对象，完整闭包搜索 | 固定对象，默认 | 变量查询，默认 |
| ---: | ---: | --- | --- | --- |
| 2 | 687 B | NO / 21 / 400 B | NO / 5 / 143 B | NO / 10 / 195 B |
| 4 | 701 B | NO / 297 / 6,978 B | NO / 5 / 143 B | NO / 20 / 299 B |
| 8 | 729 B | UNKNOWN / 1,024 / 84 B | NO / 5 / 143 B | NO / 40 / 507 B |

局部核查从模型的类型、规则和干预确认每个被忽略的动作在投影后保持状态，再对保留的动作核查闭包。因此，若原轨迹存在两次 P1 进入，投影也必须容许它。参数化查询分别核查 P1…P8，共 8 个五状态闭包。完整搜索返回的 84 B 是未决结果包；143 B 和 507 B 是可独立核查的否定结果。若增加一条让其他客户重新标记 P1 的规则，局部化前提会失效，完整轨迹可以再次出现两次 P1 进入。[规模验收脚本](measure-calnexin-history.py)

## 两个能用现有语言抓住的错误

- **守恒与交换比例。** 在泵模型副本中，仅把 `load_na` 和 `release_na` 两条规则的字面数量 3 都改成 2。钠、钾、腺苷酸的三个总量仍然守恒，“能完成两轮”也仍然成立。到第 4 步首次复位时，胞外新增 2 Na⁺、胞内新增 2 K⁺，`exchange_at_reset` 返回反例。这项检查特意选在复位时刻，正常泵在轮次中途也会暂时偏离最终交换比例。
- **两个初态里的位点刚好都同向变化。** 在铁响应模型副本中，让 `degrade_tfr` 读取 `Ferritin_5primeIRE`。仅用原来的高低铁初态，4 条预期和 2 条不变量全部通过。再加一条诊断初态 `initial case is(Iron, high) & is(Occupancy, TfR1_3primeIREs, IRP_bound)`，铁蛋白位点游离，TfR1 位点仍受保护。正确规则继续通过，读错位点的规则第 1 步就违反 `protected_tfr`。这一控制状态使包从 759 B 增至 770 B，只用于区分两个调控位点。

`--all-initials` 可以列出低铁双占据、高铁双游离、高铁仅 TfR1 受保护这三个初态的判定。铁蛋白起始为 `NO / YES / YES`，TfR1 快速降解为 `NO / YES / NO`。相对于同一三初态模型上按 `any` 提前停止，两个结果包分别从 219 B 增至 243 B 和 255 B，查询包仍各为 118 B。若限制 `--max-initials 2`，第三行显示 `UNKNOWN` 和初态数限额。JSON 中的 `usage` 可核对每行的状态数、检查次数及案例字节。

计数语法还可做一个较小的作者层简写。临时把等量的两端更新写作 `transfer 3 from NaIn to NaHeld`，再展开成现有的 `decrease` 和 `increase`。泵、四区室转运、资源池分别有 5、4、1 处可用，源码少 55、44、14 B，反向展开的模型和报告均逐字节相同。同步改错两端数量仍会破坏交换比例，前面的不变量仍有必要。

## 复跑

在仓库根目录执行以下命令。每个模型的 `expect` 和 `invariant` 都会在 `check` 时核查。

```sh
python3 -B engine/molish.py check examples/author/nucleosome-assembly.mol --compare nucleosome split_only --bindings nucleosome
python3 -B engine/molish.py check examples/author/sumo-handoff.mol --compare paired paired_without_A --bindings paired --explain
python3 -B engine/molish.py check examples/author/calnexin-cycle.mol --compare rebound rebound_without_UGGT --explain
python3 -B engine/molish.py check examples/author/sodium-potassium-pump.mol --compare completed without_k --observe two_cycles NaOut KIn ATP
python3 -B engine/molish.py check examples/author/iron-response-elements.mol --all-initials
python3 -B examples/author/measure-calnexin-history.py
```
