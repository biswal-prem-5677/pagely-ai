"""Dependency-free static check: report names that are used but never defined (typos, missing imports) and local variables that shadow imports, in every branch of every file.

    python scripts/check_names.py            # exits 1 if anything is found

Complements the tests: a test only runs the branches it reaches, this looks at all of them."""
import builtins
import sys
import symtable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPECIAL = {"__file__", "__name__", "__doc__", "__package__", "__spec__", "__builtins__", "__class__", "__path__"}


def defined_at_module(tab: symtable.SymbolTable) -> set[str]:
    return {s.get_name() for s in tab.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace() or s.is_parameter()}


def check_file(path: Path) -> list[str]:
    src = path.read_text(encoding="utf-8")
    top = symtable.symtable(src, str(path), "exec")
    known = defined_at_module(top) | set(dir(builtins)) | SPECIAL
    imported = {s.get_name() for s in top.get_symbols() if s.is_imported()}
    problems: list[str] = []

    def visit(tab: symtable.SymbolTable, module_level: bool) -> None:
        for s in tab.get_symbols():
            name = s.get_name()
            if module_level:
                undefined = s.is_referenced() and not (s.is_assigned() or s.is_imported() or s.is_namespace()) and name not in known
            else:
                undefined = s.is_global() and s.is_referenced() and name not in known
            if undefined:
                problems.append(f"{path.relative_to(ROOT)}: '{name}' is used in {tab.get_name()}() but never defined")
            elif not module_level and tab.get_type() == "function" and s.is_local() and s.is_assigned() and not s.is_parameter() and name in imported:
                problems.append(f"{path.relative_to(ROOT)}: {tab.get_name()}() assigns to '{name}', which is also an import – any earlier use in that function raises UnboundLocalError")
        for child in tab.get_children():
            visit(child, False)

    visit(top, True)
    return problems


if __name__ == "__main__":
    files = [p for d in ("pagely", "scripts", "tests") for p in (ROOT / d).rglob("*.py")] + [ROOT / "app.py"]
    problems = [m for f in sorted(files) for m in check_file(f)]
    print("\n".join(problems) if problems else f"check_names: {len(files)} files, no undefined names")
    sys.exit(1 if problems else 0)
