"""Run only the repository's approved geometry exporter, never model-generated code."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
from .generation import validate_glb
from .registry import ROOT
from ..foundation.errors import PipelineError

BUILDER_VERSION='blender-generic-2'
_gate=threading.Semaphore(1)
BUILDERS={'dc_motor','animal_cell','plant_cell','electrical_circuit','water_molecule','carbon_dioxide_molecule','generic_scene','spring_mass','atwood_pulley','physics_components','biology_lung','biology_brain','biology_kidney'}


def find_blender():
    explicit=os.getenv('BLENDER_EXECUTABLE')
    candidates=[explicit] if explicit else [shutil.which('blender'),r'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe']
    return next((str(Path(p).resolve()) for p in candidates if p and Path(p).is_file()),None)


class BlenderWorker:
    def __init__(self,root:Path,runner=None):self.root=Path(root);self.runner=runner or subprocess.run

    def build(self,builder,scene):
        if builder not in BUILDERS:raise PipelineError('UNSUPPORTED_BUILDER','No approved Blender builder exists for this topic.')
        if builder=='generic_scene':
            from .scene_spec import SceneSpec,blender_plan
            # Revalidate and rebuild from the schema at this execution boundary.
            scene=blender_plan(SceneSpec.model_validate(scene))
        executable=find_blender()
        if not executable:raise PipelineError('BLENDER_UNAVAILABLE','Blender was not found. Set BLENDER_EXECUTABLE to its executable path; the supported Three.js fallback remains available.',status=503)
        if not isinstance(scene,dict) or not 1<=len(scene.get('nodes',[]))<=300:raise PipelineError('INVALID_SCENE','The approved scene exceeds its component budget.')
        payload=dict(builder=builder,version=BUILDER_VERSION,nodes=scene['nodes'])
        serialized=json.dumps(payload,sort_keys=True,allow_nan=False)
        digest=hashlib.sha256(serialized.encode()).hexdigest()
        directory=self.root/'builds'/digest
        with _gate:
            directory.mkdir(parents=True,exist_ok=True)
            target=directory/'model.glb'
            if target.is_file():
                data=target.read_bytes();validate_glb(data);return data
            source=directory/'scene.json';source.write_text(serialized,encoding='utf-8')
            threads=max(1,min(4,int(os.getenv('BLENDER_THREADS','2'))))
            command=[executable,'--background','--threads',str(threads),'--factory-startup','--disable-autoexec','--python-exit-code','1','--python',str(ROOT/'scripts/blender/build_scene.py'),'--','--input',str(source.resolve()),'--output',str(target.resolve())]
            try:
                result=self.runner(command,cwd=ROOT,capture_output=True,text=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            except subprocess.TimeoutExpired as error:
                target.unlink(missing_ok=True)
                raise PipelineError('BLENDER_TIMEOUT','The local Blender build exceeded 120 seconds. No successful export was claimed.') from error
            except OSError as error:raise PipelineError('BLENDER_START_FAILED','The configured Blender executable could not be started.') from error
            (directory/'build.log').write_text((result.stdout or '')[-16000:]+'\n'+(result.stderr or '')[-8000:],encoding='utf-8')
            if result.returncode!=0 or not target.is_file():
                target.unlink(missing_ok=True)
                raise PipelineError('BLENDER_EXPORT_FAILED','The approved Blender builder did not export a model. The supported procedural scene remains available.')
            data=target.read_bytes();validate_glb(data)
            return data
