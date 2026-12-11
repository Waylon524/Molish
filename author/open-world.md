# 让未知事实保持未知

[受体识别模型](../examples/author/open-recognition.mol)包含两个受体和两个配体。研究问题是 R2 能否被激活。现有资料确认 R1 能识别 L1，排除 R2 识别 L1，另外两对没有定论。

```mol
open static recognizes(Receptor, Ligand)
fact recognizes(R1, L1)
deny recognizes(R2, L1)
unknown recognizes(R2, L2)
```

普通 `static` 关系中，未列出的元组为假。对于 `open static`，未列出的合法元组和显式标为 `unknown` 的元组都可真可假。三种标记互斥。世界在选择初态前确定，每条路径上的静态事实保持不变。否定条件在各自的具体世界里求值。

```sh
bin/molish check examples/author/open-recognition.mol -o recognition.json
bin/molish verify recognition.json --source examples/author/open-recognition.mol
bin/molish assist examples/author/open-recognition.mol sensitive
```

| 查询 | 四个世界的结论 | 解读 |
| --- | --- | --- |
| `known` | `YES` | 已知事实足以激活 R1 |
| `sensitive` | `CONTINGENT` | R2 能否被激活取决于它能否识别 L2 |
| `blocked` | `NO` | 禁用 R2 和 L2 对应的信号事件后，所有世界中都无法激活 R2 |

`someWorlds` 和 `allWorlds` 分别问是否至少有一个世界成立、是否每个世界都成立。每个世界内部再按查询指定的初态量词判定。出现互相矛盾的两个确定答案就足以报告 `CONTINGENT`。只看到单侧结果、仍有未决或未检查的世界时，整体返回 `UNKNOWN`。对不变量和预期，任何世界出现反例都导致 `FAIL`。

`sensitivity` 只配对其余事实完全一致、两侧答案都已确定的世界。在本例中，翻转 R2 对 L2 的识别关系会改变 2 对中的 2 对答案，翻转 R1 对 L2 的识别关系则改变 0 对。报告里的 `example` 指向一对具体的世界编号。配对数没有概率含义，部分覆盖时也不能据此排除其他影响因素。

## 预算与证书

默认最多检查 64 个世界，`--max-worlds` 接受 1 到 4,096。每个世界分别使用查询预算。N 个未知元组会产生 2 的 N 次方个世界，当前实现限制为 256 个未知元组。可以缩小实体域或用有依据的 `fact` 和 `deny` 减少枚举量。检查覆盖不全时，`check` 返回退出码 3，已发现违反要求的反例优先返回 1。

`openWorld.worlds` 保存每个赋值及其具体模型、查询和证书。状态、事件历史和 `property` 查询另有绑定整族模型的聚合证书。核查器从模型重建每个赋值，防止省略世界或复用另一个世界的证明。完整 JSON 复核还会重建敏感性结果。开放模型需要先确定定量输入，当前不能与 `--readouts` 同时使用。
