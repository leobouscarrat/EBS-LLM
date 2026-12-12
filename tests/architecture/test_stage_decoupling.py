"""
Architecture fitness tests — pipeline stage decoupling.

Rule: each stage package (relevance, extractor, novelty, scraper) may only
import from shared modules (config, schemas, db, queue) and the stdlib/third-party.
Stages must NOT import from each other. Only pipeline.py is allowed to cross
stage boundaries.

These tests parse import statements from source files directly — no AST,
no runtime imports required.
"""

import re
from pathlib import Path

SRC = Path(__file__).parent.parent.parent / "src" / "ebs_llm"

STAGES = ["relevance", "extractor", "novelty", "scraper"]

# Shared modules that any stage may import from
ALLOWED_SHARED = {"config", "schemas", "db", "queue", "models"}

_IMPORT_RE = re.compile(
    r"^\s*from \.\.([\w.]+) import|^\s*from ebs_llm\.([\w.]+) import", re.MULTILINE
)


def _stage_imports(stage: str) -> list[tuple[str, str, str]]:
    """Return list of (file, line, imported_module) for all relative imports in a stage."""
    violations = []
    stage_dir = SRC / stage
    if not stage_dir.exists():
        return violations
    for py_file in stage_dir.rglob("*.py"):
        content = py_file.read_text()
        for match in _IMPORT_RE.finditer(content):
            module = (match.group(1) or match.group(2) or "").split(".")[0]
            if module and module not in ALLOWED_SHARED:
                line_no = content[: match.start()].count("\n") + 1
                violations.append((str(py_file.relative_to(SRC.parent.parent)), line_no, module))
    return violations


def test_relevance_does_not_import_other_stages():
    violations = _stage_imports("relevance")
    assert not violations, _fmt(violations)


def test_extractor_does_not_import_other_stages():
    violations = _stage_imports("extractor")
    assert not violations, _fmt(violations)


def test_novelty_does_not_import_other_stages():
    violations = _stage_imports("novelty")
    assert not violations, _fmt(violations)


def test_scraper_does_not_import_other_stages():
    violations = _stage_imports("scraper")
    assert not violations, _fmt(violations)


def test_schemas_does_not_import_stages():
    """schemas.py is shared — it must not depend on any stage."""
    schemas_file = SRC / "schemas.py"
    if not schemas_file.exists():
        return
    content = schemas_file.read_text()
    for stage in STAGES:
        pattern = re.compile(rf"from \.{stage}|from ebs_llm\.{stage}")
        matches = list(pattern.finditer(content))
        assert not matches, (
            f"schemas.py imports from stage '{stage}' — shared modules must not depend on stages"
        )


def test_config_does_not_import_stages():
    """config.py is shared — it must not depend on any stage."""
    config_file = SRC / "config.py"
    if not config_file.exists():
        return
    content = config_file.read_text()
    for stage in STAGES:
        pattern = re.compile(rf"from \.{stage}|from ebs_llm\.{stage}")
        matches = list(pattern.finditer(content))
        assert not matches, f"config.py imports from stage '{stage}'"


def test_workers_do_not_import_each_other():
    """Concrete workers may import ``base``, never a sibling stage worker.

    ``workers/__init__.py`` is the package facade and is excluded.
    """
    workers_dir = SRC / "workers"
    concrete = {"relevance", "extractor", "normalizer", "scorer"}
    relative_re = re.compile(r"^\s*from \.(\w+)|\bebs_llm\.workers\.(\w+)", re.MULTILINE)
    violations = []
    for py_file in workers_dir.rglob("*.py"):
        own = py_file.stem
        if own == "__init__":
            continue
        content = py_file.read_text()
        for match in relative_re.finditer(content):
            module = match.group(1) or match.group(2) or ""
            if module in concrete and module != own:
                line_no = content[: match.start()].count("\n") + 1
                violations.append(
                    (str(py_file.relative_to(SRC.parent.parent)), str(line_no), f"workers.{module}")
                )
    assert not violations, _fmt(violations)


def _fmt(violations: list[tuple[str, str, str]]) -> str:
    lines = [f"  {f}:{ln} — imports from '{mod}'" for f, ln, mod in violations]
    return "Stage boundary violations:\n" + "\n".join(lines)
