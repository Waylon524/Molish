# 玉米黄质、叶黄素和抗坏血酸能说明哪些荧光变化？

[pigments.mol](pigments.mol) 把五项拟南芥研究的材料、处理和测定系列作为可绑定对象。一次色素测定与一次荧光测定可来自同一材料的不同样本。荧光中的 NPQ 指总非光化学猝灭，qE 指论文从暗松弛等观测分离出的快组分。下列光强均以 μmol photons m⁻² s⁻¹ 计。

| 原始研究 | 研究者测到了什么 | 模型采用的观测及边界 |
| --- | --- | --- |
| Niyogi 等，1998，表 1、图 4–5 | 强光 2,000、30 min 后，`npq1` 缺少由紫黄质形成的玉米黄质（Z）。在另一次约 1,080 的光照中，它仍保留头 10 s 的 NPQ 上升。`npq2` 组成型积累 Z，NPQ 诱导更快，研究报告最终幅度与 WT 相近。 | `early_signal_without_Z` 验总 NPQ 的早期上升，`fast_start_same_extent` 验动力学和幅度能分开变化。[原文](https://doi.org/10.1105/tpc.10.7.1121) |
| Pogson 等，1998，图 3 | 在 140、12 h 光周期生长并过夜暗适应后，1,083 光照 10 s 时，缺叶黄素的 `lut2` 的 NPQ 约为 WT 的三分之一，达到平台约需 120 s，WT 约需 80 s。 | `weak_early_signal` 只编码 10 s 对本论文 WT 的相对荧光值。该读数自身不能确定最终幅度或 qE。[原文](https://pmc.ncbi.nlm.nih.gov/articles/PMC23800/) |
| Müller-Moulé 等，2002，图 7 及完整叶片光诱导实验 | 150 下生长，转 1,500 强光时，抗坏血酸不足的 `vtc2-2` 仍形成 Z，形成较慢且平台较低。离体叶补抗坏血酸后，最大 NPQ 从 1.7 增至 2.0，水处理 WT 为 2.2，补充后的 WT 为 2.3；同批叶片末端的去环氧化程度也改善。 | `slow_conversion_with_low_NPQ` 保留残余转化，`paired_rescue` 只要求两种读数较水处理改善。[原文](https://doi.org/10.1104/pp.010924) |
| Li 等，2009，图 3–5 | 1,200 照光 5 min，减去暗松弛后的残余 NPQ，WT、`npq1`、`szl1 npq1` 的估算 qE 分别为 1.7、0.8 和 1.4。另行色素分析显示后两者缺 Z，双突变体富集叶黄素，并伴有其他类胡萝卜素与天线蛋白变化。 | `positive_qE_without_Z` 找到两个材料；`partial_qE_rescue` 找到双突变体及两侧对照。模型保存同条件高低关系，不能由这些差异单独确定叶黄素的作用量。[原文](https://pubmed.ncbi.nlm.nih.gov/19549928/) |
| Plumb 等，2018，图 4、7–8 | 先在 250 培养 5 周，再在 1,600 培养 7 天。`vtc2-4` 在该条件下叶片整体 Z 与 WT 相近，随后阶梯光照荧光测定的最大 NPQ 低于 WT。另一等位基因 `vtc2-1` 的 Z 则低于 WT。 | `bulk_Z_with_lower_NPQ` 保留 `vtc2-4` 的共现。全叶色素与急性光脉冲中各天线局部可用的 Z、总 NPQ 与 qE，分别需要各自的测量。[原文](https://doi.org/10.1093/jxb/ery170) |

## 能从两篇结果一起推出什么？

`same_NPQ_sign_two_contexts` 找到 `M02vtc2` 与 `P18vtc24`。两篇都观测到总 NPQ 低于各自 WT。前者测到急性强光中新生 Z 较慢，后者测到长期高光后的体相 Z 仍接近 WT。因此，若未来文献只给出“低抗坏血酸材料的 NPQ 低于 WT”，AI 无法据此为它补上“叶片 Z 低于 WT”。两项研究用的等位基因、光史和测量时间不同，无法用这对记录判定两种材料的限速步骤。Kappel 等对叶龄及波动光史的考察进一步限定了外推范围，详见同目录光史模型。[2002 年原文](https://doi.org/10.1104/pp.010924) · [2018 年原文](https://doi.org/10.1093/jxb/ery170) · [2025 年原文](https://doi.org/10.1093/jxb/eraf035)

## 复核

在 `github-release` 目录运行以下命令。

```sh
python3 -B engine/molish.py check examples/author/npq-literature/pigments.mol --explain --reachable-bindings positive_qE_without_Z s
python3 -B engine/molish.py compile examples/author/npq-literature/pigments.mol -o /tmp/molish-pigments.cbor
```

默认预算下 9/9 条断言通过。9 个材料／测定系列中，`positive_qE_without_Z` 有 2 个文献记录匹配。其余行只表示资料库缺少所需记录。最后一项跨论文查询的解释列出 6 个有各自来源的正事实和 1 项对象不等判断。这些都是 0 步的已知事实组合；生物过程的发生顺序由同目录的机制模型另行表达。

源文本 5,002 B。保留 5 个 `source` 和 24 个 `claim` 时，规范 CBOR 模型为 1,684 B；仅删除这两类声明后为 992 B。五项研究的来源与逐事实关联在该模型中合计占 692 B。
