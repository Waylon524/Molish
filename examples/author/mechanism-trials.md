# 用四个细胞与分子机制试写 Molish

四个例子使用同一版 `.mol` 编译器和默认搜索预算，共有 16 条查询预期及 8 条不变量。下表列出完整模型的 CBOR 大小，含作者名称表及已声明的文献记录。查询包和结果包另计。步数来自证书重放，表示离散规则的执行次数。

| 可运行模型 | 模型大小 | 正常轨迹与对照 |
| --- | ---: | --- |
| [动粒与有丝分裂检查点](kinetochore-checkpoint.mol) | 628 B | 两个动粒各执行一次 `attach`，第 3 步启动后期。单独禁止任一个动粒附着，都能证明后期不可达。 |
| [成熟 SREBP2 的核输入](nuclear-cargo-import.mol) | 1,047 B | 第 2 步货物与 importin β 一起抵达核内，释放货物的一条见证共 4 步。禁止 Ran 进入 GTP 态，仍能得到结合态抵达，核内游离则不可达。 |
| [前体 mRNA 的两步剪接](pre-mrna-splicing.mol) | 557 B | 第 1 步生成套索–外显子 2 中间体，第 2 步连接外显子。禁用第一步，第二步因缺少分支键而不可达。禁用第二步，中间体仍可达。 |
| [出芽酵母复制起点许可](replication-origin-licensing.mol) | 528 B | 一条路径依次装载 Mcm、进入 S 期、启动复制。禁用装载后不能启动。把启动次数计入查询历史后，核查全部 5 个可达状态即可证明同一起点最多启动一次。 |

## 四个刻意改错的对照

- **动粒**　将 `begin_anaphase` 中的 `all is(Attachment, Kinetochore, attached)` 换成只检查 K1 的 `is(Attachment, K1, attached)`。`attach(K1) → begin_anaphase` 随即违反不变量，返回 `k=K2`。只检查 K2 则返回 K1。模型把“附着”限定为可满足检查点的附着，省略抑制信号的生成与清除。[Rieder 等，1995](https://pubmed.ncbi.nlm.nih.gov/7642709/)
- **核输入**　从 `cross_pore` 的效果中移除受体的两项位置更新，两步后出现结合双方分处两个区室的反例。另一种改法是只漏掉货物核内位置的 `add`。此时货物没有位置，“结合伙伴不能分处两地”依然通过，“每个蛋白必须有位置”抓到错误。位置关系的 `key(1)` 保证每个分子**至多**有一个位置。模型覆盖一次直接装载、穿孔和释放，未建模受体回收及 Ran 梯度维持。对穿孔的查询只适用于这个抽象。[Nagoshi 等，1999](https://pmc.ncbi.nlm.nih.gov/articles/PMC25438/)
- **剪接**　在 `ligate` 末尾追加 `& remove linkage(BranchAO2, IntronP5)`，让两外显子连接时又误断了分支键。查询“外显子可以连接”仍通过。检查套索和磷酸连接的两条不变量都返回 `branch → ligate` 这条两步反例，其中磷酸检查指出 `p=IntronP5`。例子只描述已组装剪接体中两个剪接位点的键交换，终点取在脱支之前。[Ruskin 等，1984](https://pubmed.ncbi.nlm.nih.gov/6088074/)
- **复制许可**　只从 `load_mcm` 去掉 `is(Phase, G1)`。3 条查询预期仍全部通过，但“最多启动一次”返回 `load_mcm → enter_s → fire → load_mcm → fire`。这一条件合并了酵母细胞抑制重复许可的多条调控途径。该反例演示单起点模型失去阶段约束的后果，无法据此推断某一个真实调控蛋白失活就足以造成再复制。[Nguyen 等，2001](https://www.nature.com/articles/35082600)

## 四项优化的验收

1. **干预查询复用目标。** 剪接中的 `query intermediate_without_ligation = intermediate without ligate` 继承中间体原有的 3 个条件，少写 72 B。以首次试写的四份模型为基线，7 处改用引用，分别省 28、117、85、2 B，共 232 B。原有 20 项检查和展开写法的模型、查询及结果包逐字节相同。带参数的引用还继承绑定名称和初态量词。
2. **全组成员条件。** `all is(Attachment, Kinetochore, attached)` 编译时展开。32 个动粒的守卫从 1,012 B 缩为 41 B，模型仍为 1,105 B，证明仍能指明具体成员。下表将其与另一种可行建模方式对照，即每次附着和脱离时同步更新“尚未附着数”。

   | 动粒数 | 列举各成员的模型包 | 用额外计数的模型包 | 全部未附着起步，默认预算 |
   | ---: | ---: | ---: | --- |
   | 2 | 628 B | 727 B | 两种写法都在 3 步启动后期 |
   | 8 | 713 B | 769 B | 两种写法都在 9 步启动后期 |
   | 32 | 1,105 B | 986 B | 两种写法都达到 1,024 个状态上限，返回 `UNKNOWN` |

   逐一禁止 32 个成员中的任意一个附着，全组语法 32 次均返回可核查的 `NO`。计数写法对照验证了禁止首个和末个动粒，两次都耗尽预算。从 31 个已附着的初态开始，全组规则在默认预算内返回 `attach(K32) → begin_anaphase`。
3. **解释合取条件为何不可达。** 核输入模型禁止 Ran 进入 GTP 态后，“货物在核内”和“货物游离”分别可达。`--explain` 核查原来的 259 B 结果包，再从同一初态按同一干预遍历，得到胞质游离、胞质结合、核内结合各 1 个状态，核内游离 0 个。该查询增加 617 B 紧凑 JSON 解释，模型、查询和证明增加 0 B。含变量的目标按同一组绑定求值；若解释预算耗尽，报告将频数标为下界。
4. **查询与不变量读取有限事件历史。** 复制许可用 `occurs fire >= 2` 查找重复启动，从机制中删掉 `Starts` 计数及其更新效果。剪接用 `sequence branch then ligate` 确认正序，还单独检查是否存在已经连接、此前从未分支的前缀。若改写第二步使它能在初态直接连接，后一条不变量会给出一步 `ligate` 反例。时序查询的模型与删除这些查询的模型逐字节相同。

| 检查 | 旧计数模型的查询 / 结果 | 事件历史的查询 / 结果 | 新版纳入状态数 |
| --- | ---: | ---: | ---: |
| 复制启动可达 | 148 / 206 B | 74 / 119 B | 5 |
| 禁用装载后不可启动 | 151 / 190 B | 77 / 107 B | 2 |
| 每条路径至多启动一次 | 148 / 211 B | 74 / 128 B | 5 |
| 允许再次装载时找到两次启动 | 148 / 226 B | 74 / 135 B | 7 |
| 剪接按规定顺序完成并已连接外显子 | — | 87 / 135 B | 3 |
| 剪接不能重复分支 | — | 74 / 146 B | 3 |

复制模型从 579 B 降至 528 B。剪接模型追加时序检查后仍为 557 B。上表记录开发阶段的测量。v1.0 的时序查询直接绑定模型，结果同时绑定模型与查询。存在多个事件次序时，同一生物状态可能有多种历史，需要分别核查，闭包也可能随之扩大。

## 在仓库根目录重跑

```sh
python3 -B engine/molish.py check examples/author/kinetochore-checkpoint.mol --compare onset without_K2
python3 -B engine/molish.py check examples/author/nuclear-cargo-import.mol --compare released released_without_GTP --explain
python3 -B engine/molish.py check examples/author/pre-mrna-splicing.mol --observe both_steps linkage --explain
python3 -B engine/molish.py check examples/author/replication-origin-licensing.mol --observe initiated License --explain
```

这些命令运行原始模型。要重放上面的反例，可在对应模型的副本中只改所列的一项，再运行同一条命令。
