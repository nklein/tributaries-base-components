"""Component code never touches gRPC or protobuf: it imports only the public
plumbing API (tributaries_base.plumbing), plus the standard library and
ordinary packages. See CLAUDE.md."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "src" / "tributaries_base"
COMPONENT_DIRS = ["sources", "adapters", "models", "sinks", "gui"]
FORBIDDEN = ("grpc", "google.protobuf", "protovalidate", "tributaries.")


def imports(path: Path) -> list[str]:
    """Every module a file imports, with relative imports made absolute."""
    package = ".".join(("tributaries_base", *path.relative_to(PACKAGE).parent.parts))
    found = []
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.rsplit(".", node.level - 1)[0] if node.level > 1 else package
                found.append(f"{base}.{node.module}" if node.module else base)
            else:
                found.append(node.module or "")
    return found


def test_components_import_only_the_public_plumbing_api():
    problems = []
    for directory in COMPONENT_DIRS:
        for path in sorted((PACKAGE / directory).rglob("*.py")):
            for module in imports(path):
                bad_package = module.startswith(FORBIDDEN) or module in ("grpc", "tributaries")
                plumbing_internals = module.startswith("tributaries_base.plumbing.")
                if bad_package or plumbing_internals:
                    problems.append(f"{path.relative_to(PACKAGE)}: imports {module}")
    assert problems == []
