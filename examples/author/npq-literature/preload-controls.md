# 离体叶绿体、类囊体对照

这个[可执行观测表](preload-controls.mol)收录两项独立于拟南芥完整叶片的实验。

| 原始实验 | 观察与局限 | 可查的结论 |
| --- | --- | --- |
| [Gilmore 与 Yamamoto 1991，图 6](https://doi.org/10.1104/pp.96.2.635) | 在渗透冲击后的豌豆叶绿体中，先照光形成玉米黄质（Z），再用 DTT 阻止后续脱环氧化。暗 3 min 后再照，Z 相关猝灭能更快出现、幅度更大。两组均含 60 mM 抗坏血酸。 | `preload_with_vde_blocked` 可核对「再照时无需重新合成 Z」与「两组均有抗坏血酸」。该比较没有检验降低抗坏血酸对预载色素样品的作用。 |
| [Rees 等 1992，原文摘要](https://doi.org/10.1007/BF00049532) | 在菠菜离体类囊体中消散跨膜 pH 梯度，按外液 pH 滴定。在有还原剂的条件下，预照叶片制备的类囊体在 pH 5–7.6 的部分条件下显示更大的猝灭，低温荧光谱类似 qE。用铁氰化物还能产生另一种猝灭，加入抗坏血酸能将其逆转，其光谱特征有别于 qE。 | `reduced_pH_titration` 与 `ascorbate_reverses_other_signal` 分别返回这两项观测。在这种制备中，整个荧光信号对抗坏血酸的响应不能单独作为 qE 响应的判据。 |

两项实验均未在完整拟南芥叶片中同时匹配初始有效色素池、腔内酸化过程和 PsbS，再比较低抗坏血酸与对照的快速 qE 幅度。`synthesis.mol` 给出的这个条件，仍是区分备选解释的待测情形。

发行目录下运行 `python3 -B engine/molish.py check examples/author/npq-literature/preload-controls.mol --explain` 可按来源核对三条查询。
