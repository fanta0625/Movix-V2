# Repository Guidelines

## 语言与协作约定

本仓库默认使用中文沟通。除非用户明确要求英文，否则 Agent 的阶段性说明、最终总结、计划、代码解释和文档说明都应使用中文。

代码标识符、模块名、提交信息和公共 API 按项目已有英文命名风格保持不变。不要把 Python 类名、函数名、文件名翻译成中文。

开始新任务前，优先读取：

```text
docs/PROJECT_CONTEXT.md
```

然后只读取和当前任务相关的详细文档，不要每次通读全部 docs。

## 项目结构

Movix v2 是 Python 3.11+ 项目，使用 `src/` layout。

当前主要模块：

```text
src/movix/core/       Timeline Core、Project JSON、基础编辑语义
src/movix/compiler/   Simple Plan JSON -> Core Project
examples/             可运行演示
tests/core/           Core 契约测试
tests/compiler/       Compiler 契约测试
docs/                 项目文档和契约
```

文档已经分级：

```text
docs/DOCUMENTATION_INDEX.md     文档总索引
docs/PROJECT_CONTEXT.md         当前短上下文入口
docs/product/                   产品定位
docs/architecture/              阶段架构
docs/core/                      Core 规格和 Python API
docs/formats/                   Project JSON / Simple Plan JSON
```

## 模块边界

必须保持依赖方向清晰：

```text
movix.core      不依赖 compiler、ui、app
movix.compiler  可以依赖 core
movix.ui        后续可以依赖 core
movix.app       后续负责组装 core、compiler、ui
```

当前核心原则：

```text
Core 是工程真相。
Compiler 只生成合法 Core Project。
UI 以后只是 Core 的视图，不持有工程真相。
QGraphicsItem 不能成为工程数据源。
```

## 开发命令

当前环境没有强制安装 pytest。优先使用标准库 unittest：

```powershell
python -m unittest discover
```

运行示例：

```powershell
python examples\simple_plan_to_project.py
```

如果需要以 editable 模式安装：

```powershell
python -m pip install -e .
```

不要假设 `pytest` 已安装。只有在用户明确安装或项目配置加入 pytest 后，才把 pytest 作为默认测试命令。

## 代码风格

使用 4 空格缩进、类型注解和显式导入。

现有 Core 值对象倾向于：

```python
@dataclass(frozen=True, slots=True)
```

领域校验失败使用：

```python
CoreError
ErrorCode
```

时间相关逻辑必须使用：

```python
Time
FrameRate
TimeRange
```

不要用 float 表示工程时间。

命名约定：

```text
模块 / 函数 / 变量：snake_case
类 / 枚举：PascalCase
私有 helper：前缀 _
```

公共 API 导出需要同步维护对应包的 `__init__.py`。

## 测试规则

测试使用 `unittest.TestCase` 风格。

约定：

```text
测试文件：test_*.py
测试方法：test_*
契约测试类：*ContractTests
```

断言领域错误时优先使用：

```python
expect_core_error
```

修改以下内容时必须补充或更新测试：

```text
Core 行为
时间和帧率规则
Project JSON 保存 / 加载
Simple Plan Compiler 输出
公开 API
```

## 文档维护规则

文档是项目契约的一部分。

修改公开行为或格式时，必须同步更新相关文档：

```text
Core 语义 -> docs/core/
Project JSON -> docs/formats/PROJECT_JSON_V0_1.md
Simple Plan -> docs/formats/SIMPLE_PLAN_JSON_V0_1.md
模块边界 -> docs/architecture/
当前阶段状态 -> docs/PROJECT_CONTEXT.md
```

新增长文档时，必须在：

```text
docs/DOCUMENTATION_INDEX.md
```

登记。

## Git 约定

提交信息使用简洁的 `scope: summary`：

```text
docs: organize documentation hierarchy
core: add timeline validation
compiler: support simple plan metadata
tests: cover project json round trip
examples: add simple plan demo
```

保持提交聚焦。不要把无关重构、格式化和功能改动混在同一个提交里。

## Skills 使用策略

不要一开始就创建大量 Codex skills。

当前优先级：

```text
AGENTS.md              项目级协作规则
docs/PROJECT_CONTEXT.md 当前项目短上下文
docs/DOCUMENTATION_INDEX.md 文档地图
```

只有当某类任务反复出现、流程稳定、跨对话复用价值明显时，再创建 skill。

适合以后抽成 skill 的候选：

```text
Movix Core 契约开发流程
Movix 文档维护流程
Movix UI ViewModel 开发流程
Movix release/checklist 流程
```

skill 应保持短小，只放 Agent 不容易从仓库上下文自动推断出的流程。详细项目事实仍应放在 docs，而不是塞进 skill。
