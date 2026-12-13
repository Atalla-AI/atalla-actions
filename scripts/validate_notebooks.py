"""Static validation of notebook sources (never executes them).

Active molab notebooks must be ordinary sequential cells in the managed environment: no custom environments, no target trees,
no loader-path tricks, no launcher shims, no main function/guard/app.run in cell-paste scripts. Historical evidence files are exempt.
"""
import ast
import json
import pathlib
import re
import sys

FORBIDDEN = [
    (r"\bvenv\b|\bvirtualenv\b", "custom virtual environment"),
    (r"\buv\s+(venv|pip|run|sync)\b|\bconda\s+(create|install|activate)\b|\bpixi\b", "custom uv/conda/pixi environment"),
    (r"--target\b", "separate pip --target tree"),
    (r"LD_LIBRARY_PATH", "artificial CUDA loader path"),
    (r"\bsys\.path\s*\.\s*(insert|append)|\bsys\.path\s*\+?=", "manual sys.path edit"),
    (r"[\"']-S[\"']", "interpreter -S flag"),
    (r"--ignore-installed|--force-reinstall|--break-system-packages|--trusted-host|--extra-index-url", "unsafe pip flag"),
    (r"\bsudo\b|\bapt(-get)?\s+install", "global system change"),
]
PASTE_FORBIDDEN = [
    (r"^def\s+main\s*\(", "main function"),
    (r"__name__\s*==\s*[\"']__main__[\"']", "main guard"),
    (r"\.run\s*\(\s*\)\s*$", "app.run call"),
]
STRING = re.compile(r"(\"\"\"|''').*?\1", re.S)


def check_source(text: str, *, paste: bool, name: str = "<notebook>") -> list[str]:
    problems = []
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        return [f"{name}: syntax error line {error.lineno}"]
    code = _executable_view(tree)
    for pattern, label in FORBIDDEN:
        for m in re.finditer(pattern, code, re.M):
            line = code[:m.start()].count("\n") + 1
            if not _is_comment(code, m.start()):
                problems.append(f"{name}:{line}: {label}")
    if paste:
        for pattern, label in PASTE_FORBIDDEN:
            for m in re.finditer(pattern, text, re.M):
                problems.append(f"{name}:{text[:m.start()].count(chr(10)) + 1}: {label}")
        if "# %%" not in text:
            problems.append(f"{name}: cell-paste script has no '# %%' markers")
    else:  # native marimo app
        names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
        if "import marimo" not in text or "marimo.App" not in text:
            problems.append(f"{name}: not a marimo app")
        if re.search(r"__name__\s*==|app\.run\(", text):
            problems.append(f"{name}: native app must not contain a main guard or app.run")
        if "main" in names:
            problems.append(f"{name}: function named main")
    return problems


def _executable_view(tree: ast.AST) -> str:
    """Source with comments and docstrings removed: prose may say what the code refuses; only executable code is judged."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(getattr(first, "value", None), ast.Constant) and isinstance(first.value.value, str):
                first.value.value = ""
    return ast.unparse(tree)


def _is_comment(code: str, pos: int) -> bool:
    start = code.rfind("\n", 0, pos) + 1
    return code[start:pos].lstrip().startswith("#")


def check_tree(root: str, *, paste_glob="*.py", exempt=(), native_glob=None) -> list[str]:
    problems = []
    base = pathlib.Path(root)
    for path in sorted(base.glob(paste_glob)):
        if path.name in exempt or path.name.startswith("_"):
            continue
        problems += check_source(path.read_text(), paste=True, name=str(path))
    if native_glob:
        for path in sorted(base.glob(native_glob)):
            problems += check_source(path.read_text(), paste=False, name=str(path))
    return problems


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--glob", default="*.py")
    ap.add_argument("--native-glob")
    ap.add_argument("--exempt", default="", help="comma-separated file names (historical evidence)")
    args = ap.parse_args()
    found = check_tree(args.root, paste_glob=args.glob, native_glob=args.native_glob, exempt=tuple(filter(None, args.exempt.split(","))))
    print(json.dumps({"problems": found}, indent=1) if found else "notebook sources ok")
    sys.exit(1 if found else 0)
