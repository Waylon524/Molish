# 谓词、模块与性质声明

## 复用条件

[受体示例](../examples/author/predicates.mol)将识别、配体在场和受体静息合并为一个有类型的谓词。同一组条件可以用于规则、查询和不变量。

```mol
predicate available(r: Receptor, l: Ligand) =
    recognizes(r, l)
    & is(Availability, l, present)
    & is(Activity, r, resting)

rule activate(r: Receptor, l: Ligand)
    when available(r, l)
    -> set(Activity, r, active)

query candidates(r: Receptor, l: Ligand) = available(r, l)
invariant no_wrong_pair = not (available(R2, L1))
```

谓词声明和每次调用都会检查参数类型。可以引用先前声明的谓词，不能递归或写入状态。没有参数时写 `predicate ready() = ...` 并用 `ready()` 调用。谓词在编译时按类型化变量展开，枚举值和字段名保持原义。用于成员计数时，展开后的每个条件都必须是涉及该成员的关系或分组状态测试。

将声明分行时，后续行缩进并放在 `=`、`->` 或 `&` 之后，也可用 `when`、`&`、`->`、`without` 或 `by` 等引导续行。诊断标明声明的起始行。

## 导入本地模块

将上述谓词保存到主模型旁的 [molecular/binding.mol](../examples/author/molecular/binding.mol)，再在模型中用 `import molecular.binding` 代替谓词声明。导入位置必须在所需的类型、关系和状态声明之后。

模块名以点分隔，始终相对主模型所在目录解析。模块可包含谓词、模板和其他导入。重名、循环、越出目录的路径和第 65 层嵌套都会报错。同一个文件多次导入只处理一次。研究报告在 `inputs.model.imports` 中记录每个模块实际读取的文件及其 SHA-256。分享模型时保留这些相对路径。
