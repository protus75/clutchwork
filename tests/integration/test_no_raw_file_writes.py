# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Scans every clutch package module's AST and fails if any code calls write_text or write_bytes directly instead of going through the filesystem seam.
# relates: [clutch/mcp.py]
# owner: engine
# verified: f13e1fcc
# hash: f7630ab4b83110d93e0052fcad6756a0d45fdd1fcbadc57434b01801915bdf58
import ast
from pathlib import Path


def test_no_raw_file_writes():
    root = Path(__file__).resolve().parents[2] / "clutch"
    violations = []
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        violations.extend(
            f"{path.relative_to(root)}:{node.lineno}"
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"write_text", "write_bytes"}
        )
    assert not violations, violations
