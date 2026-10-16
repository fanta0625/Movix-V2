"""Regenerate Program semantic vector expected values (development helper).

Not collected by pytest (``_`` prefix). It reuses the exact vector test's
project/correlation/variant helpers so the canonical JSON ``expected`` fields
are produced from the current ``movix.program`` implementation. Run:

    python -m tests.program._generate_program_vectors
"""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import replace

from movix.core._project_snapshot import create_project_semantic_snapshot

from tests.program import test_program_semantic_vectors as vectors


def _regenerate_case(document, case, source_context) -> None:
    project = vectors._project_from_case(document, case)
    variant = case.get("input_variant")
    is_core_corruption = isinstance(variant, str) and variant.startswith(
        "core_corruption_"
    )
    if is_core_corruption:
        correlation = vectors._make_correlation(project, document, case)
        vectors._apply_post_correlation_variant(project, variant)
    else:
        vectors._apply_post_correlation_variant(project, variant)
        correlation = vectors._make_correlation(project, document, case)

    result = vectors._evaluate_case(project, correlation, case)
    case["expected"] = vectors.result_to_vector_value(result)

    for additional in case.get("additional_evaluations", ()):
        additional_project = vectors.project_from_dict(
            deepcopy(additional["project"]),
            source_context=source_context,
        )
        additional_correlation = replace(
            correlation,
            project_snapshot=create_project_semantic_snapshot(
                additional_project
            ),
        )
        additional_result = vectors._evaluate_case(
            additional_project,
            additional_correlation,
            case,
        )
        additional["expected"] = vectors.result_to_vector_value(
            additional_result
        )


def main() -> None:
    for path, document in vectors.VECTOR_DOCUMENTS:
        for case in document["cases"]:
            _regenerate_case(document, case, vectors.VECTOR_SOURCE_CONTEXT)
        path.write_text(
            json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"regenerated {path.name}")


if __name__ == "__main__":
    main()
