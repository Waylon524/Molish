# 对任意初始分子数证明性质

[分子加工模型](../examples/author/inductive-processing.mol)中，每次加工消耗 1 个未加工分子，产生 1 个已加工分子。两个池的合计始终不变，已加工数始终不低于初值。

```mol
rule process when Fresh >= 1 -> decrease Fresh by 1 & increase Done by 1

theorem conserved = Fresh + Done == initial(Fresh + Done) by induction
theorem progress = Done >= initial(Done) by induction
theorem remaining = Fresh <= initial(Fresh) by induction
```

在源码根目录运行以下命令。

```sh
python3 engine/molish.py check examples/author/inductive-processing.mol -o induction.json
```

`initial(E)` 表示同一条运行起点的表达式值。示例中两个具体初态的总数分别为 32 和 5,005。证明没有使用这两个数，也没有枚举可达状态。固定计数器、单位、规则及其绑定方式后，结论对任意合法的初始计数向量和计数上限成立。改变规则、计数器集合或模型封包后，需要重新核查。它不对任意实体数、拓扑或未声明的反应作出承诺。

## 证明的范围

表达式 E 使用与普通计数条件相同的同单位线性算术，至少引用一个计数器。左右必须是同一个正规化表达式，例如 `A + B` 与 `B + A` 等价。支持 `==`、`<=`、`>=`。比较的基例由 E 在初态等于自身直接得到。

对每条规则，核查器按更新前的计数求出变化量 ΔE。证明 `>=` 要求 ΔE 非负，证明 `<=` 要求 −ΔE 非负，证明等式要同时验证两个方向。没有修改相关计数器的规则变化量为零。所有绑定共享同一组计数更新，额外的离散条件及干预只会减少可执行的事件。

若变化式本身的所有系数和常数都非负，检查即可结束。否则，证明可以引用同一条规则中的一项线性守卫。例如下面的更新使 A + B 改变 K − L，守卫保证它非负。

```mol
rule flow when 2 * K >= 2 * L -> decrease A by L & increase B by K
theorem nondecreasing = A + B >= initial(A + B) by induction
```

各方向目前最多引用一项守卫。无法完成证明时返回 `UNKNOWN`，并在报告的 `ruleChecks` 中标明未能证明的规则。这并不意味着已找到反例。普通 `invariant` 仍可用于搜索给定初态下的反例。符号证明过程中采用精确整数运算，若将表达式具体化为某个初态的值时超出 MolIR 的无符号 32 位常量范围，则跳过该项具体化。

## 机器格式与独立复核

沿用确定性 CBOR 封包。种类 15 是归纳命题，载荷为 `[modelDigest, [name, op, E]]`。比较码 0、3、5 依次表示等于、小于等于、大于等于。E 是标准的 `[unit, constant, terms]`，计数器编号严格递增。种类 16 是结果，载荷为 `[modelDigest, queryDigest, verdict, rows]`。0 表示证明成立，2 表示未决且 `rows` 必须为空。

证明按机器规则编号升序逐条覆盖，每行为 `[ruleId, ...steps]`。等式的两个步骤依次对应 ΔE 与 −ΔE，不等式只有一个步骤。令 D 为该步骤的待证非负式。

- 空步骤 `[]` 要求 D 的常数和所有系数非负。
- 步骤 `[index, reverse, n, d]` 引用从 0 起编号的规则守卫，将其化为 G ≥ 0。`reverse=0` 取左减右，1 取右减左。严格不等式再减 1，等式允许两个方向，排除不等号 `!=`。正整数 n、d 须使 dD − nG 的常数和所有系数非负。

验证器从可信模型重建每条规则的变化式，核查摘要、覆盖范围和各项推导。下面的脚本从报告中取出单条定理，按模型、命题、结果三份独立输入验证。对外交换时，请另外核对模型和命题是否为预期版本。

```sh
python3 - <<'PY'
import json
from pathlib import Path
report = json.loads(Path("induction.json").read_bytes())
theorem = report["theorems"]["conserved"]
for name, value in (("model", report["modelCbor"]), ("query", theorem["queryCbor"]),
                    ("result", theorem["resultCbor"])):
    Path(name + ".cbor").write_bytes(bytes.fromhex(value))
PY
python3 engine/molish.py verify result.cbor --model model.cbor --query query.cbor
```
