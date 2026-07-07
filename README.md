# Movix v2

Movix v2 is an AI-programmable timeline engine and editable video project system.

The current goal is not to generate a final rendered video directly. The goal is:

```text
materials + user intent
        ↓
editable Timeline project
```

This repository is still in active early development. This README is a development entry point, not a final product document.

## Current Status

Current stage:

```text
v0.2-alpha
```

Completed so far:

- Timeline Core v0.1
- Project JSON v0.1 persistence
- Simple Plan JSON v0.1 contract
- Simple Plan compiler
- Pure Python TimelineViewModel
- Minimal readonly Qt Timeline Viewer
- Contract tests

Current working pipeline:

```text
Simple Plan JSON
        ↓
compile_simple_plan()
        ↓
Timeline Core Project
        ↓
Project JSON save / load
        ↓
TimelineViewModel
        ↓
Readonly Qt Timeline Viewer
```

## Repository Layout

```text
src/movix/core/          Timeline Core and Project JSON
src/movix/compiler/      Simple Plan compiler
src/movix/ui/viewmodel/  UI-framework-independent timeline view data
src/movix/ui/qt/         PySide6 / QGraphicsView readonly viewer
tests/                   Contract tests
examples/                Runnable examples
docs/                    Product, architecture, core, and format docs
```

## Development Context

Start here before making changes:

```text
AGENTS.md
docs/PROJECT_CONTEXT.md
docs/DOCUMENTATION_INDEX.md
```

Detailed contracts live under:

```text
docs/core/
docs/formats/
docs/architecture/
docs/product/
```

## Run Tests

The default test command is:

```powershell
python -m unittest discover
```

Latest known result:

```text
121 tests OK, 1 skipped
```

The skipped test is expected when PySide6 is not installed.

## Run Examples

Compile a demo Simple Plan into Project JSON:

```powershell
python examples\simple_plan_to_project.py
```

Run the readonly timeline viewer:

```powershell
python examples\timeline_viewer.py
```

The timeline viewer requires PySide6. If PySide6 is not installed, install it before running the viewer:

```powershell
python -m pip install PySide6
```

Core, compiler, and ViewModel do not depend on PySide6.

## Design Boundaries

Core is the source of truth:

```text
Project / Timeline / Track / Clip
```

ViewModel is display data:

```text
TrackView / ClipView / TimeTick
```

Qt objects are rendering details:

```text
QGraphicsScene / QGraphicsItem / QGraphicsView
```

Important dependency rules:

```text
core must not import compiler or UI
compiler may import core
ui.viewmodel may import core, but not PySide6
ui.qt may import core, ui.viewmodel, and PySide6
```

## Next Work

Likely next steps:

- Validate the readonly Qt viewer with PySide6 installed.
- Add more Project JSON demo fixtures.
- Prepare the first editable UI command path.
- Keep `docs/PROJECT_CONTEXT.md` updated as the project moves forward.
