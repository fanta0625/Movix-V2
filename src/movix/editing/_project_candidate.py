from __future__ import annotations

from copy import deepcopy

from movix.core._target_project import _TargetProject


def clone_target_project(project: _TargetProject) -> _TargetProject:
    """Return a validated target Project with no writable aliases."""
    if not isinstance(project, _TargetProject):
        raise TypeError("project must be a target Project")
    cloned = deepcopy(project)
    cloned.validate()
    return cloned
