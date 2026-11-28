"""STRAT-13: the standalone documentation audit runs after clean extraction."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from tools.strategy_documentation_audit import (
    REQUIRED_DOCUMENTS,
    REQUIRED_PATHS,
    audit,
    main,
)

ROOT = Path(__file__).resolve().parents[2]


def build_tree(root: Path, skip=(), empty=()):
    for relative in REQUIRED_PATHS:
        path = root / relative
        if path.suffix:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# placeholder\n", encoding="utf-8")
        else:
            path.mkdir(parents=True, exist_ok=True)
    for name, markers in REQUIRED_DOCUMENTS.items():
        if name in skip:
            continue
        body = "" if name in empty else "# Document\n\n" + "\n".join(markers) + "\n"
        (root / name).write_text(body, encoding="utf-8")
    return root


def test_standalone_audit_passes_on_the_project():
    ok, problems = audit(ROOT)
    assert ok, problems


def test_missing_document_fails():
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = build_tree(Path(directory), skip=("STRATEGY_TEST_REPORT.md",))
        ok, problems = audit(root)
        assert not ok
        assert any("MISSING_DOCUMENT" in item for item in problems)


def test_empty_document_fails():
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = build_tree(Path(directory), empty=("STRATEGY_CONFIGURATION.md",))
        ok, problems = audit(root)
        assert not ok
        assert any("EMPTY_DOCUMENT" in item for item in problems)


def test_missing_required_section_fails():
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = build_tree(Path(directory))
        (root / "STRATEGY_DECISION_CODES.md").write_text("# Codes\n", encoding="utf-8")
        ok, problems = audit(root)
        assert not ok
        assert any("MISSING_SECTION" in item for item in problems)


def test_incorrect_package_structure_fails():
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = build_tree(Path(directory))
        (root / "app" / "strategy" / "__init__.py").unlink()
        ok, problems = audit(root)
        assert not ok
        assert any("MISSING_REQUIRED_PATH" in item for item in problems)


def test_optional_foundation_files_are_not_required():
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = build_tree(Path(directory))
        ok, _ = audit(root)
        assert ok


def test_cli_exit_codes_and_output(capsys):
    assert main(["--root", str(ROOT)]) == 0
    output = capsys.readouterr().out
    assert "PASS" in output

    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        root = build_tree(Path(directory), skip=("STRATEGY_ARCHITECTURE.md",))
        assert main(["--root", str(root)]) == 1
        output = capsys.readouterr().out
        assert "FAIL" in output and "MISSING_DOCUMENT" in output


def test_cli_is_runnable_as_a_script_from_the_package_root():
    result = subprocess.run(
        [sys.executable, "tools/strategy_documentation_audit.py", "--root", "."],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "STRATEGY DOCUMENTATION AUDIT: PASS" in result.stdout
