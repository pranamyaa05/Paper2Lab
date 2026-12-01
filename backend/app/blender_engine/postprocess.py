"""Application-owned subprocess wrapper for Blender GLB post-processing."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

log = logging.getLogger("paper2lab.blender.postprocess")

MAX_GLB_BYTES = 1_950_000


def postprocess_with_blender(
    raw_glb: bytes,
    meta: dict[str, Any],
    *,
    blender_exe: str | Path,
    script_path: str | Path,
    out_dir: str | Path | None = None,
    stem: str = "recon_model",
    timeout: int = 60,
) -> tuple[bytes, Path | None]:
    """
    Auto-import a Manifold3D GLB into Blender to apply PBR shaders (glass, liquid,
    glowing ray beams), spawn animated photon/field streams and pivot Actions,
    and re-export a clean GLB (+ optional .blend).
    """
    exe = Path(blender_exe)
    script = Path(script_path)
    if not exe.exists() or not script.exists():
        raise FileNotFoundError("Blender executable or postprocess script is missing.")

    save_dir = Path(out_dir).resolve() if out_dir else None
    if save_dir:
        save_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="p2l-blender-", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)
        in_glb = tmp_path / "input.glb"
        meta_json = tmp_path / "meta.json"
        out_glb = (save_dir / f"{stem}.glb") if save_dir else (tmp_path / "output.glb")
        out_blend = (save_dir / f"{stem}.blend") if save_dir else None

        in_glb.write_bytes(raw_glb)
        meta_json.write_text(json.dumps(meta, allow_nan=False), encoding="utf-8")

        cmd = [
            str(exe),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(script.resolve()),
            "--",
            "--input",
            str(in_glb),
            "--meta",
            str(meta_json),
            "--output",
            str(out_glb),
        ]
        if out_blend:
            cmd.extend(["--blend", str(out_blend)])

        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=flags)
        if proc.returncode != 0 or not out_glb.is_file():
            err = (proc.stderr or proc.stdout or "").strip()[-400:]
            raise RuntimeError(f"Blender post-process exited {proc.returncode}: {err}")

        data = out_glb.read_bytes()
        if len(data) < 20 or data[:4] != b"glTF":
            raise RuntimeError("Blender post-process produced invalid GLB output.")
        if len(data) > MAX_GLB_BYTES:
            raise RuntimeError(f"Blender GLB ({len(data)} bytes) exceeds base64 transfer limit.")
        return data, out_blend
