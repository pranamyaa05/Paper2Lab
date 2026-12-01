"""Run AI-written build() code safely.

1. validate_code: an AST allow-list. No imports, classes, with/try, global names, dunder or underscore
   attributes, eval/exec/open and friends. Only the toolkit in cadkit.py plus numpy and math are visible.
2. run_code: the code runs in a separate Python process in isolated mode with a CPU limit, a file-size
   limit and a wall-clock timeout. It only writes mesh arrays to a temp file; the server never executes it.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

MAX_CODE_CHARS = 12_000
MAX_NODES = 2_500
TIMEOUT_S = 40
CPU_S = 30

BANNED_NODES = (ast.Import, ast.ImportFrom, ast.ClassDef, ast.With, ast.AsyncWith, ast.AsyncFunctionDef, ast.Global, ast.Nonlocal,
                ast.Try, ast.Raise, ast.Delete, ast.Yield, ast.YieldFrom, ast.Await, ast.GeneratorExp, ast.Lambda)
BANNED_NAMES = {"eval", "exec", "compile", "open", "input", "breakpoint", "getattr", "setattr", "delattr", "globals", "locals", "vars",
                "dir", "type", "object", "super", "os", "sys", "subprocess", "socket", "builtins", "importlib", "memoryview", "help", "exit", "quit"}
BANNED_ATTRS = {"system", "popen", "fork", "load", "loads", "dump", "dumps", "tofile", "fromfile", "save", "savez", "ctypeslib", "ctypes",
                "f_globals", "gi_frame", "mro", "subclasses", "format_map"}


class CodeError(Exception):
    """The model's code was rejected, or failed when run. The message is sent back to the model."""


def validate_code(code: str) -> None:
    if not isinstance(code, str) or not code.strip():
        raise CodeError("no code was provided")
    if len(code) > MAX_CODE_CHARS:
        raise CodeError(f"the code is longer than {MAX_CODE_CHARS} characters; make it shorter and reuse helper functions or loops")
    try:
        tree = ast.parse(code, mode="exec")
    except SyntaxError as e:
        raise CodeError(f"syntax error on line {e.lineno}: {e.msg}") from e
    count, has_build = 0, False
    for node in ast.walk(tree):
        count += 1
        if count > MAX_NODES:
            raise CodeError("the code is too complex; simplify it")
        if isinstance(node, BANNED_NODES):
            raise CodeError(f"'{type(node).__name__}' is not allowed (no imports, classes, with/try, lambdas or generators; the whole toolkit, np and math are already defined)")
        if isinstance(node, ast.Name) and (node.id in BANNED_NAMES or node.id.startswith("__")):
            raise CodeError(f"the name '{node.id}' is not allowed")
        if isinstance(node, ast.Attribute) and (node.attr.startswith("_") or node.attr in BANNED_ATTRS):
            raise CodeError(f"the attribute '.{node.attr}' is not allowed")
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and "__" in node.value:
            raise CodeError("strings containing '__' are not allowed")
        if isinstance(node, ast.FunctionDef) and node.name == "build" and node.col_offset == 0:
            has_build = True
    if not has_build:
        raise CodeError("define a top-level function build() that returns a dict {part_id: solid}")


RUNNER = r'''
import importlib.util, math, sys
try:
    import resource
except ImportError:
    resource = None
import numpy as np
code_path, kit_path, out_path, cpu = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4])
if resource is not None:
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu))
    resource.setrlimit(resource.RLIMIT_FSIZE, (64_000_000, 64_000_000))
spec = importlib.util.spec_from_file_location("cadkit", kit_path)
kit = importlib.util.module_from_spec(spec); spec.loader.exec_module(kit)
SAFE = {n: __builtins__[n] if isinstance(__builtins__, dict) else getattr(__builtins__, n) for n in
        ("range", "len", "min", "max", "abs", "sum", "enumerate", "zip", "float", "int", "round", "list", "tuple", "dict", "sorted",
         "bool", "str", "reversed", "any", "all", "pow", "divmod", "isinstance", "set", "True", "False", "None", "print", "slice", "map", "filter")}
env = {"__builtins__": SAFE, "np": np, "math": math, **kit.NAMESPACE}
exec(compile(open(code_path).read(), "<design>", "exec"), env)
result = env["build"]()
if not isinstance(result, dict) or not result:
    raise ValueError("build() must return a non-empty dict {part_id: solid}")
arrays = {}
for name, solid in result.items():
    if not hasattr(solid, "to_mesh"):
        raise ValueError(f"build()['{name}'] is not a solid (got {type(solid).__name__})")
    m = solid.to_mesh()
    arrays[f"v__{name}"] = np.asarray(m.vert_properties[:, :3], dtype=np.float64)
    arrays[f"f__{name}"] = np.asarray(m.tri_verts, dtype=np.int64)
np.savez(out_path, **arrays)
'''


def run_code(code: str) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Return {part_id: (vertices, triangles)} from the code, or raise CodeError with a message for the model."""
    validate_code(code)
    kit = Path(__file__).with_name("cadkit.py")
    with tempfile.TemporaryDirectory(prefix="p2l-sandbox-", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "design.py").write_text(code, encoding="utf-8")
        (tmp_path / "runner.py").write_text(RUNNER, encoding="utf-8")
        out = tmp_path / "out.npz"
        sub_env = (
            {"SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows"), "OMP_NUM_THREADS": "1"}
            if os.name == "nt"
            else {"PATH": "/usr/bin:/bin", "OMP_NUM_THREADS": "1"}
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(tmp_path / "runner.py"), str(tmp_path / "design.py"), str(kit), str(out), str(CPU_S)],
                capture_output=True, text=True, timeout=TIMEOUT_S, cwd=tmp, env=sub_env,
            )
        except subprocess.TimeoutExpired as e:
            raise CodeError("the code took too long to run; use fewer shapes or smaller loops") from e
        if proc.returncode != 0 or not out.exists():
            lines = [line for line in proc.stderr.strip().splitlines() if line.strip()]
            raise CodeError("the code failed when run: " + " | ".join(lines[-3:])[:600])
        with np.load(out) as data:
            parts = sorted({key[3:] for key in data.files if key.startswith("v__")})
            return {name: (np.array(data[f"v__{name}"]), np.array(data[f"f__{name}"])) for name in parts}
