# 组合机制与跨尺度安全性

[可逆转化模型](../examples/author/modular-cycle.mol)把 4 个分子分在原料池和产物池中。正向、逆向转化共用一个门控位点。任意一方取走分子后都要先占住门，释放分子时才能交还它。

在仓库根目录运行下面的命令。

```sh
python3 engine/molish.py check examples/author/modular-cycle.mol -o /tmp/cycle.json
```

## 用端口共享状态

[转化模块](../examples/author/mechanisms/convert.mol)把输入、输出和门控位点声明为端口。每次实例化都会创建独立的暂存池和阶段位点。

```mol
module Conversion
port counter Src unit molecule
port counter Dst unit molecule
port state Gate = idle, busy
param Batch
local counter Held unit molecule max $Batch
local state Phase = empty, loaded

rule take when is(Gate, idle) & is(Phase, empty) & Src >= $Batch
    -> decrease Src by $Batch & increase Held by $Batch & set(Gate, busy) & set(Phase, loaded)
rule release when is(Gate, busy) & is(Phase, loaded) & Held >= $Batch
    -> decrease Held by $Batch & increase Dst by $Batch & set(Gate, idle) & set(Phase, empty)

guarantee protected = not (is(Gate, idle) & Held > 0)
```

主模型先声明 `Fresh`、`Done` 和 `Gate`，再把它们绑定到两个实例。逆向转化交换了两个计数端口。

```mol
use mechanisms.convert as process(Src=Fresh, Dst=Done, Gate=Gate, Batch=1)
use mechanisms.convert as recover(Src=Done, Dst=Fresh, Gate=Gate, Batch=1)
always total = Fresh + Done + process__Held + recover__Held == 4
```

- `mechanisms.convert` 对应主文件目录下的 `mechanisms/convert.mol`。编译器记录导入文件的相对路径和 SHA-256 摘要，拒绝越出目录的符号链接。普通 `import` 仍可加载谓词和模板。
- 计数端口检查单位，位点端口检查枚举值及顺序。所有端口都必须绑定，同一实例的两个端口不能绑定到同一字段。只读端口可以写成 `port counter Src unit molecule readonly` 或 `port state Gate readonly = idle, busy`。只读端口禁止在本实例中写入。
- `param` 接受自然数，通过 `$Batch` 引用。模块规则可以读写声明的固定位点和计数器，不能直接引用外部名称。主模型可用 `实例名__局部名` 引用局部字段、规则和保证。
- 每条 `guarantee` 表达一个可检查的安全性质，例如单条比较或禁止若干条件同时成立。多条保证分别声明。

### 检查外部规则的干扰

检查器先在相同初态下禁用其他规则，单独检查每个实例。组合后的保证会再次作为全模型不变量接受检查。后续证明只能使用在组合模型中已经核查的结论。报告的 `modules` 同时列出单独检查的 `isolated` 和全模型检查的 `composed`。

在主模型末尾加入下面的规则即可复现干扰。

```mol
rule break_lock when is(Gate, busy) -> set(Gate, idle)
```

`process__protected` 在单独检查时通过。组合后，`process__take` 取走一个分子，随后 `break_lock` 提前开门，此时暂存池仍有分子。检查结果为 `FAIL`，`interferingTrace` 会列出这两步。

## 用粗模型证明细模型的安全性质

[粗模型](../examples/author/coarse/cycle.mol)每步直接转化一个分子，省去暂存池和门控位点。它声明了 `always conserved = Raw + Product == 4`。细模型把暂存中的分子计入原来所在的一侧。

```mol
refine transfer = coarse.cycle preserves conserved
    via Raw=Fresh + process__Held, Product=Done + recover__Held
```

检查器先核查粗模型的安全性质，然后核查每个细模型初态都投影到合法的粗模型初态。每一步细模型转移投影后，粗状态可以保持不变，也可以沿一条合法的粗模型转移前进。取走分子时粗状态不变，释放时才发生转化。示例检查覆盖 13 个细模型状态和 5 个粗模型状态，包括两个方向的转移。

粗模型必须是具体模型，动态状态限于固定位点和计数器。每个粗字段恰好映射一次。计数器接受同单位的线性表达式，至少含一个细模型计数器。位点需要相同的有序枚举。性质须是单条无变量的安全不变量，粗模型中不能嵌套 `refine`。该检查支持安全性质沿投影传递，不能据此推断两者的必达性、速率或轨迹等价。

### 读懂证书与反例

`refinements.transfer` 包含粗模型摘要、性质名称、`queryCbor` 和 `resultCbor`。查询封装号为 21，绑定细模型摘要、粗模型包、禁止条件、字段映射和预算。结果封装号为 22，绑定细模型和查询的摘要。`refinement.verify_refinement` 可直接核查两份原始 CBOR 和细模型包。

| 检查结果 | 证书结论 | 核查内容 |
| --- | --- | --- |
| `PASS` | `YES` | 两份状态集各自包含所有初态，对后继封闭，满足粗模型安全性质及逐步投影条件。 |
| `FAIL` | `NO` | 从指定初态重放事件，确认粗性质违反、初态映射错误或某一步无法匹配。 |
| `UNKNOWN` | `UNKNOWN` | 预算内未完成，无可复用的证明或反例。 |

例如把两个实例的 `Batch` 都改为 2，分子总数仍然守恒，但一次释放会改变两个分子的归属，无法对应粗模型的一步。这里的 `FAIL` 指出投影关系不成立。

默认两侧合计上限为 1,024 个状态、100,000 次检查和 65,536 字节证书。每个展开状态预留一次检查和所有候选规则绑定所需的检查次数。`--max-checks` 可以调整检查预算。
