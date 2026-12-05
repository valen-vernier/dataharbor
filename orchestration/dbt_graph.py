"""Lightweight dbt graph discovery used by the Dagster asset definitions.

Dagster does not need a compiled dbt manifest here: the graph is derived from
``ref()`` and ``source()`` calls in the project files. This keeps definitions
loads fast and independent from warehouse connectivity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_REF_PATTERN = re.compile(r"{{\s*ref\(\s*['\"]([^'\"]+)['\"]\s*\)\s*}}")
_SOURCE_PATTERN = re.compile(
    r"{{\s*source\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)\s*}}"
)
_LAYER_ORDER = {"seeds": 0, "staging": 1, "core": 2, "marts": 3}


@dataclass(frozen=True)
class DbtNode:
    """A seed or model in the dbt project."""

    name: str
    layer: str
    kind: str
    dependencies: tuple[str, ...] = ()
    path: str = ""

    @property
    def is_seed(self) -> bool:
        """Whether this node is a dbt seed."""
        return self.kind == "seed"


def _dependencies(sql: str) -> set[str]:
    dependencies = set(_REF_PATTERN.findall(sql))
    for schema, table in _SOURCE_PATTERN.findall(sql):
        dependencies.add(f"{schema}.{table}")
    return dependencies


def discover_dbt_graph(project_dir: Path) -> list[DbtNode]:
    """Return seeds and models with dependencies resolved from project files."""
    project_dir = Path(project_dir)
    nodes: dict[str, DbtNode] = {}

    seeds_dir = project_dir / "seeds"
    if seeds_dir.exists():
        for path in sorted(seeds_dir.glob("*.csv")):
            nodes[path.stem] = DbtNode(
                name=path.stem,
                layer="seeds",
                kind="seed",
                path=str(path.relative_to(project_dir)),
            )

    models_dir = project_dir / "models"
    if models_dir.exists():
        for path in sorted(models_dir.rglob("*.sql")):
            dependencies = _dependencies(path.read_text(encoding="utf-8"))
            nodes[path.stem] = DbtNode(
                name=path.stem,
                layer=path.parent.name,
                kind="model",
                dependencies=tuple(sorted(dependencies)),
                path=str(path.relative_to(project_dir)),
            )

    missing: dict[str, list[str]] = {}
    for node in nodes.values():
        unknown = [
            dependency
            for dependency in node.dependencies
            if not _is_raw_source(dependency) and dependency not in nodes
        ]
        if unknown:
            missing[node.name] = unknown
    if missing:
        raise ValueError(f"dbt graph contains unresolved refs: {missing}")

    return sorted(
        nodes.values(),
        key=lambda node: (_LAYER_ORDER.get(node.layer, 99), node.name),
    )


def _is_raw_source(dependency: str) -> bool:
    return dependency.startswith("raw.") and len(dependency) > len("raw.")


__all__ = ["DbtNode", "discover_dbt_graph"]
