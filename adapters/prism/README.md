# 用 PRISM 计算指定时间内达到目标的概率

此可选适配器回答“在给定速率和初态下，模型在 t 秒以内至少一次达到指定状态的概率是多少”。输入是一份普通 `.mol` 模型、一条已命名的状态查询，以及独立的速率配置。规则守卫、具体分子绑定、状态更新和查询中的干预均使用 Molish 核心执行。

例如，将以下模型保存为 `binding.mol`。

```mol
model IrreversibleBinding
use occupancy
actors Ligand = A
sites Pocket = B
rule attach = bind(A, B)
query attached = bound(A, B)
```

将反应处于可执行状态时的有效速率写入 `binding.json`。此处的每秒一次是演示用假设。对于科研参数，`source` 可记录文献或测量记录及适用条件。

```json
{
  "query": "attached",
  "timeSeconds": 1,
  "rateUnit": "s^-1",
  "rateScope": "perEnabledBinding",
  "rates": {
    "attach": {"value": 1, "source": "Assumed constant for this example"}
  }
}
```

准备 Molish 核心和 PRISM 4.11，并让 PRISM 能找到 Java。在本目录运行下列命令。独立解压适配器时，用 `--engine-dir` 指向 Molish 包内含 `author.py` 的 `engine` 目录。适配器位于 Molish 源码树内时可省略该参数。

```sh
python3 molish_prism.py binding.mol binding.json --engine-dir /path/to/molish/engine \
  --prism /path/to/prism/bin/prism --output report.json --export-dir prism-inputs
```

成功的报告给出 `probability`、配置中的速率及来源、模型和查询摘要，以及 PRISM 版本、计算设置和后端输入摘要。该例一秒内的结合概率约为 0.63212056。加上 `--export-dir` 可取出实际交给 PRISM 的模型和性质文件。返回 `BLOCKED` 时，查看 `diagnostic` 定位所缺参数或映射条件，再重新运行。

## 速率如何计入

每个当前可执行且会改变状态的具名规则绑定，按对应作者规则的速率独立计时。多个不同绑定若通往同一状态，其速率相加。两个竞争事件的速率分别为 a 和 b，每次只有一个能先发生时，首次事件的总速率为 a+b。零表示显式关闭该随机事件。漏填仍可发生的竞争事件会改变分母，因此须补足参数才能计算。

本版处理单一初态、以秒为单位的有限时限、常数有效速率及普通状态查询。达到目标后即可停止扩展该路径。适配器按有限预算展开所有相关的正速率路径，超限会返回诊断。一次机制事件可能对应任意长的等待时间，动画播放时长不参与换算。若原始数据给的是二级反应速率常数，须先依据拷贝数、体积和所采用的动力学约定建立适用的有效速率。

PRISM 给出的概率是指定模型、参数和数值设置下的结果。报告记录的计算容差用于数值求解，参数本身的实验误差需另行评估。[PRISM 连续时间模型](https://www.prismmodelchecker.org/manual/ThePRISMLanguage/ContinuousTime/)
