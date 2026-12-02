"""Run AI-written build() code safely.

1. validate_code: an AST allow-list. No imports, classes, with/try, global names, dunder or underscore
   attributes, eval/exec/open and friends. Only the toolkit in cadkit.py plus numpy and math are visible.
2. run_code: the code runs in a separate Python process in isolated mode with a CPU limit, a file-size
   limit and a wall-clock timeout. It only writes mesh arrays to a temp file; the server never executes it.
"""
from __future__ import annotations

import ast
import hashlib
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from ..core.generation_trace import record, stage

MAX_CODE_CHARS = 12_000
MAX_NODES = 2_500
TIMEOUT_S = 40
CPU_S = 30
MAX_OUTPUT_BYTES = 64_000_000

BANNED_NODES = (ast.Import, ast.ImportFrom, ast.ClassDef, ast.With, ast.AsyncWith, ast.AsyncFunctionDef, ast.Global, ast.Nonlocal,
                ast.Try, ast.Raise, ast.Delete, ast.Yield, ast.YieldFrom, ast.Await, ast.GeneratorExp, ast.Lambda)
BANNED_NAMES = {"eval", "exec", "compile", "open", "input", "breakpoint", "getattr", "setattr", "delattr", "globals", "locals", "vars",
                "dir", "type", "object", "super", "os", "sys", "subprocess", "socket", "builtins", "importlib", "memoryview", "help", "exit", "quit"}
BANNED_ATTRS = {"system", "popen", "fork", "load", "loads", "dump", "dumps", "tofile", "fromfile", "save", "savez", "ctypeslib", "ctypes",
                "f_globals", "gi_frame", "mro", "subclasses", "format_map"}


class CodeError(Exception):
    """The model's code was rejected, or failed when run. The message is sent back to the model."""


class CodeTimeout(CodeError):
    category = "cad_timeout"
    stage = "cad_execution"


CQ_CALLS = frozenset({"cq_block", "cq_round", "cq_bore", "cq_revolve", "cq_translate", "cq_join", "cq_cut"})
CAD_CALLS = CQ_CALLS | frozenset({
    "move", "rotate", "scale", "union", "subtract", "intersect", "hull", "mirror_x", "ellipsoid", "sphere",
    "box", "rounded_box", "cylinder", "capsule", "torus", "lathe", "extrude_polygon", "loft",
    "tube", "curve", "helix", "vessel", "test_tube", "flame", "liquid", "array_polar", "array_linear",
})


def validate_cad_program(code: str) -> None:
    """Allow only literal CAD data, local geometry references and approved calls."""
    validate_code(code)
    root = ast.parse(code)
    if len(root.body) != 1 or not isinstance(root.body[0], ast.FunctionDef):
        raise CodeError("Supply a single build() function containing CAD calls and a final return dictionary.")
    build = root.body[0]
    if build.name != "build" or build.decorator_list or build.returns or ast.dump(build.args) != ast.dump(ast.parse("def build(): pass").body[0].args):
        raise CodeError("build() takes no arguments, decorators or annotations.")
    names: set[str] = set()

    def expression(node):
        if isinstance(node, ast.Constant) and (node.value is None or type(node.value) in (int, float, str)):
            if type(node.value) in (int, float) and not -360 <= node.value <= 360:
                raise CodeError("CAD numeric literals must be in the range -360 to 360.")
            return
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)) and isinstance(node.operand, ast.Constant) and type(node.operand.value) in (int, float):
            expression(node.operand)
            return
        if isinstance(node, ast.Name) and node.id in names:
            return
        if isinstance(node, (ast.List, ast.Tuple)):
            for item in node.elts:
                expression(item)
            return
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in CAD_CALLS:
            for item in node.args:
                expression(item)
            for keyword in node.keywords:
                if not keyword.arg or keyword.arg.startswith("_"):
                    raise CodeError("Use ordinary named CAD arguments.")
                expression(keyword.value)
            return
        raise CodeError("CAD expressions must use literals, earlier geometry names and approved toolkit calls.")

    for statement in build.body[:-1]:
        if not isinstance(statement, ast.Assign) or len(statement.targets) != 1 or not isinstance(statement.targets[0], ast.Name):
            raise CodeError("Only simple local assignments may precede the return statement.")
        name = statement.targets[0].id
        if name in names or name in CAD_CALLS or name.startswith("_"):
            raise CodeError("Use a unique local name for each CAD assignment.")
        expression(statement.value)
        names.add(name)
    final = build.body[-1]
    if not isinstance(final, ast.Return) or not isinstance(final.value, ast.Dict):
        raise CodeError("Return a dictionary of stable part IDs to solids.")
    keys = [key.value if isinstance(key, ast.Constant) else None for key in final.value.keys]
    if any(not isinstance(key, str) for key in keys) or len(set(keys)) != len(keys):
        raise CodeError("Returned part IDs must be unique string literals.")
    for value in final.value.values:
        expression(value)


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
import importlib.util, io, math, sys


def windows_cpu_limit(seconds):
    import ctypes
    from ctypes import wintypes

    # https://learn.microsoft.com/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information
    job_object_basic_limit_information = 2
    job_object_limit_process_time = 0x2

    class BasicJobLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.GetCurrentProcess.argtypes = ()
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = BasicJobLimits(
        PerProcessUserTimeLimit=seconds * 10_000_000,
        LimitFlags=job_object_limit_process_time,
    )
    configured = kernel.SetInformationJobObject(
        job, job_object_basic_limit_information, ctypes.byref(limits), ctypes.sizeof(limits)
    )
    if not configured or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    # Keep the handle for the lifetime of this worker. The OS closes it on exit.
    return job


code_path, kit_path, cq_path, out_path, cpu, max_bytes = sys.argv[1:]
output_limit = int(max_bytes)
if sys.platform == "win32":
    worker_job = windows_cpu_limit(int(cpu))
else:
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (int(cpu), int(cpu)))
    resource.setrlimit(resource.RLIMIT_FSIZE, (output_limit, output_limit))


class LimitedOutput(io.BufferedWriter):
    def write(self, data):
        if self.tell() + memoryview(data).nbytes > output_limit:
            raise ValueError("mesh output exceeds the file size limit; use less detailed geometry")
        return super().write(data)


import numpy as np
spec = importlib.util.spec_from_file_location("cadkit", kit_path)
kit = importlib.util.module_from_spec(spec); spec.loader.exec_module(kit)
SAFE = {n: __builtins__[n] if isinstance(__builtins__, dict) else getattr(__builtins__, n) for n in
        ("range", "len", "min", "max", "abs", "sum", "enumerate", "zip", "float", "int", "round", "list", "tuple", "dict", "sorted",
         "bool", "str", "reversed", "any", "all", "pow", "divmod", "isinstance", "set", "True", "False", "None", "print", "slice", "map", "filter")}
env = {"__builtins__": SAFE, "np": np, "math": math, **kit.NAMESPACE}
cqkit = None
if cq_path:
    cq_spec = importlib.util.spec_from_file_location("cqkit", cq_path)
    cqkit = importlib.util.module_from_spec(cq_spec)
    cq_spec.loader.exec_module(cqkit)
    env.update(cqkit.NAMESPACE)
with open(code_path, encoding="utf-8") as source:
    exec(compile(source.read(), "<design>", "exec"), env)
result = env["build"]()
if not isinstance(result, dict) or not result:
    raise ValueError("build() must return a non-empty dict {part_id: solid}")
arrays = {}
for name, solid in result.items():
    if cqkit is not None and cqkit.is_brep(solid):
        vertices, triangles = cqkit.tessellate(solid)
        engine = "cadquery"
    elif hasattr(solid, "to_mesh"):
        m = solid.to_mesh()
        vertices, triangles = m.vert_properties[:, :3], m.tri_verts
        engine = "manifold3d"
    else:
        raise ValueError(f"build()['{name}'] is not a solid (got {type(solid).__name__})")
    arrays[f"v__{name}"] = np.asarray(vertices, dtype=np.float64)
    arrays[f"f__{name}"] = np.asarray(triangles, dtype=np.int64)
    arrays[f"e__{name}"] = np.asarray(engine)
with LimitedOutput(io.FileIO(out_path, "w")) as output:
    np.savez(output, **arrays)
'''


def run_code(code: str, *, restricted: bool = False) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Return {part_id: (vertices, triangles)} from the code, or raise CodeError with a message for the model."""
    with stage("cad_validation"):
        if restricted:
            validate_cad_program(code)
        else:
            validate_code(code)
        digest = hashlib.sha256(code.encode()).hexdigest()
        record("cad_validated", program=digest, restricted=restricted, output=code)
    kit = Path(__file__).with_name("cadkit.py")
    uses_cq = restricted and any(isinstance(node, ast.Name) and node.id in CQ_CALLS for node in ast.walk(ast.parse(code)))
    cq_path = str(kit.with_name("cqkit.py")) if uses_cq else ""
    with tempfile.TemporaryDirectory(prefix="p2l-sandbox-", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        (tmp_path / "design.py").write_text(code, encoding="utf-8")
        (tmp_path / "runner.py").write_text(RUNNER, encoding="utf-8")
        out = tmp_path / "out.npz"
        env = {"OMP_NUM_THREADS": "1"}
        if sys.platform == "win32":
            # Python's Windows subprocess needs SystemRoot to load system assemblies.
            if "SystemRoot" in os.environ:
                env["SystemRoot"] = os.environ["SystemRoot"]
            if uses_cq:
                env["USERPROFILE"] = tmp
        else:
            env["PATH"] = "/usr/bin:/bin"
        try:
            started = time.monotonic()
            record("cad_worker_started", program=digest, engine="cadquery" if uses_cq else "manifold3d")
            proc = subprocess.run(
                [sys.executable, "-I", "-X", "utf8", str(tmp_path / "runner.py"), str(tmp_path / "design.py"),
                 str(kit), cq_path, str(out), str(CPU_S), str(MAX_OUTPUT_BYTES)],
                capture_output=True, encoding="utf-8", errors="replace", timeout=TIMEOUT_S, cwd=tmp, env=env,
            )
        except subprocess.TimeoutExpired as e:
            record("cad_worker_finished", program=digest, category="cad_timeout", seconds=round(time.monotonic() - started, 3))
            raise CodeTimeout(f"Component CAD execution exceeded the {TIMEOUT_S} second worker limit.") from e
        record("cad_worker_finished", program=digest, status=proc.returncode, seconds=round(time.monotonic() - started, 3))
        if proc.returncode != 0 or not out.exists():
            lines = [line for line in proc.stderr.strip().splitlines() if line.strip()]
            raise CodeError("the code failed when run: " + " | ".join(lines[-3:])[:600])
        if out.stat().st_size > MAX_OUTPUT_BYTES:
            raise CodeError("mesh output exceeds the file size limit; use less detailed geometry")
        with np.load(out, allow_pickle=False) as data:
            parts = sorted({key[3:] for key in data.files if key.startswith("v__")})
            meshes = {name: (np.array(data[f"v__{name}"]), np.array(data[f"f__{name}"])) for name in parts}
            engines = {name: str(data[f"e__{name}"]) for name in parts}
            record("cad_meshes", program=digest, engines=engines, output={name: {"vertices": len(verts), "triangles": len(faces), "engine": engines[name]}
                                                        for name, (verts, faces) in meshes.items()})
            return meshes
