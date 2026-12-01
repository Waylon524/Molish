# PsbS 丰度、腔侧感受位点与跨膜质子梯度

[psbs.mol](psbs.mol) 中的 `appreciable_qE` 表示在各实验规定的光照窗口内观察到明显的快速耗散组分。叶绿素荧光测得的总 NPQ 还包含慢组分，突变体也可以有小的残余读数。`leaf_reference` 取本实验的阳性对照为参照。基因剂量实验的对照是野生型，位点实验的对照是在相应背景中补回完整 PsbS 的植株。`above_wild_type` 只用于叶片表达量系列。模型的等级递增仅表示达到相应读数档位，步数没有时间单位。

| 原始研究与证据用途 | 实验条件与所用观测 | 对应查询 | 原文 |
|---|---|---|---|
| Li 等，2000，Nature 403, 391–395。直接观测，用于建模 | 叶片强光诱导和暗恢复实验。缺失 PsbS 的 npq4-1 严重丧失快速 qE，野生型有明显响应。缺失株仍能在强光中积累玉米黄质。模型取前一项荧光对照。 | `appreciable_qE`，初态 1、3 | [图 1、表 1](https://doi.org/10.1038/35000131) |
| Li、Gilmore、Niyogi，2002，JBC 277, 33590–33597。直接观测，用于建模 | 二倍体杂合株仅有一个正常 psbS 拷贝，其 PsbS 蛋白与 qE 分别达野生型的 58% 和 60%。在叶片中保留了快速响应，但低于完整剂量的对照。 | `appreciable_qE`、`leaf_reference`，初态 2、3 | [原始研究](https://pubmed.ncbi.nlm.nih.gov/12110676/) |
| Li 等，2002，PNAS 99, 15222–15227。直接观测，用于建模 | 2,000 μmol 光子 m⁻² s⁻¹ 光照 10 分钟，并扣除暗恢复后的残余 NPQ。估计 qE 为 npq4 0.2、野生型 1.7、过表达系 L5 3.4、L17 3.3。两个过表达系共用一个排序类别。 | `above_wild_type`，初态 3、4 | [图 4 及正文](https://pmc.ncbi.nlm.nih.gov/articles/PMC137571/) |
| Li 等，2004，JBC 279, 22866–22874。直接观测，用于建模 | 在 npq4-1 背景比较 PsbS 互补植株。Glu122、Glu226 两个腔侧残基同时替换，快速 qE 消失；单独替换任何一个，qE 均介于双替换和完整蛋白对照之间。这批互补材料中 PsbS 丰度高于野生型。保留的原生位点数为 0、1、2。 | `appreciable_qE`、`leaf_reference`，初态 5–7 | [原始研究](https://doi.org/10.1074/jbc.M402461200) |
| Johnson、Ruban，2011，JBC 286, 19973–19981。直接观测，用于建模 | 从预照光的 npq4 叶片分离完整叶绿体。光照 5 分钟，常规对照几乎无 NPQ；增强跨膜 ΔpH 后出现明显耗散，撤光后超过 90% 快速消退。作者估算两种条件的腔内 pH 分别为 5.6 和 3.9。模型编码两种处理与响应，适用范围限于这个离体体系。 | `appreciable_qE`，初态 8、9 | [图 1–3](https://pmc.ncbi.nlm.nih.gov/articles/PMC3103371/) |
| Chen 等，2024 在线、2025 年刊，Plant Communications 6, 101179。独立文献，事后回验 | 从 npq4-1 互补株中选择 PsbS 接近原生丰度的植株。完整蛋白恢复野生型 qE；两个腔侧感受位点都替换时，荧光猝灭受显著抑制。图 2 使用成熟叶片，诱导光为 700 μmol 光子 m⁻² s⁻¹，5 分钟读幅度。该文两个位点记作 E69、E173。 | `appreciable_qE`、`leaf_reference`，初态 10、11 | [图 2](https://pmc.ncbi.nlm.nih.gov/articles/PMC11783875/) |

前五篇给出了 4 条规则和 9 个初态。回验第六篇时保留了全部规则，只增加两个近原生丰度的位点组合及文献与验收记录。双替换组合的全部可达状态只有初态，明显 qE 不可达。完整蛋白组合经 `psbs_response`、`reference_capacity` 达到对照档位。这是用独立已发表数据检验一个未参与建模的组合。文中 H3 变体有近正常的诱导动力学和更慢的暗恢复，当前三个幅度查询无法区分这两项读数。[Chen 等，图 2C](https://pmc.ncbi.nlm.nih.gov/articles/PMC11783875/)

可从仓库根目录运行 `python3 engine/molish.py check examples/author/npq-literature/psbs.mol --all-initials`。默认搜索预算下，11 个初态的 3 个查询均给出确定结果，14 条带条件的期望全部通过。`.mol` 源文件 4,656 B，含 6 项来源的模型 CBOR 为 2,086 B。三个查询各自的完整结果 CBOR 为 405、461、379 B。
