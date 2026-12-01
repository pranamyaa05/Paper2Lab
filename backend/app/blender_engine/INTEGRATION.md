Paper2Lab diagram to Blender integration
paper2lab_adapter.py bridges the response from the app's existing
POST /api/v1/diagram/analyze endpoint to blender_generator.py.

For component-separated structures, use the semantic path: vision_contract.py
defines a structured vision prompt and validator; semantic_builder.py converts
validated analysis into the Blender spec. It supports independent primitive and
ellipsoid components plus sampled centerline tubes, useful as a base for visible
vessels, axons, fibers, and similar structures.

For a local demonstration, semantic_builder.generate_demo_asset(...) runs the
whole Blender export step in background mode and returns the local .glb, .blend,
and manifest paths. A local FastAPI route can return those paths or expose them as
static URLs; the frontend then loads the GLB using its existing R3F canvas.
Pipeline
1. The existing API decodes the uploaded image and runs Gemini Vision.
2. Its reasoning engine validates the returned generic spec.
3. For the existing coarse generic output, use paper2lab_adapter.to_blender_spec(response).
   For rich semantic output, validate it with vision_contract.validate_analysis()
   and use semantic_builder.to_blender_spec(result).
4. Persist the result with write_blender_spec(response, path).
5. To create a GLB, call generate_glb(...) with the configured Blender executable,
   this folder's blender_generator.py, and a per-job output directory.
6. Return the generated GLB URL alongside the existing API response. The browser can
   load the GLB for richer geometry while continuing to use the original validated
   simulation spec for parameter controls, equations, and its 60 fps simulation.
For semantic analysis, replace step 3–5 with:
from blender_engine.semantic_builder import generate_demo_asset
from blender_engine.vision_contract import validate_analysis

semantic = validate_analysis(gemini_semantic_json)
asset = generate_demo_asset(
    semantic,
    blender_exe=BLENDER_EXE,
    generator_script=BLENDER_ENGINE_DIR / "blender_generator.py",
    outdir=LOCAL_DEMO_OUTPUT / job_id,
    job_id=job_id,
)
# Return a URL for asset["glb_path"] and the manifest to the browser.
The browser loads the GLB with Three.js GLTFLoader (or R3F's useLoader / Drei
useGLTF) and uses manifest component IDs to power selection and labels. For a
local showcase, serve the output directory from the app's backend; no cloud
deployment or Blender MCP connection is required.

Example backend call (inside a future route or background job):
from blender_engine.paper2lab_adapter import generate_glb

result = generate_glb(
    analysis_response,
    blender_exe=settings.blender_executable,
    generator_script=BLENDER_ENGINE_DIR / "blender_generator.py",
    outdir=job_output_dir,
    name=job_id,
)
Keep generated files in an application-managed job directory. Do not take output
paths from the image or model response. The generator itself accepts only its
validated JSON schema and a fixed set of geometry builders; it does not execute
Gemini-generated Python.
Current adapter scope
- paper2lab_adapter.py converts generic Gemini scenes containing boxes, spheres,
  cylinders, cones, and capsules. Capsules are represented as scaled UV spheres.
- semantic_builder.py creates independently selectable components from validated
  semantic JSON and supports ellipsoids, primitives, and centerline tubes.
- Keeps the app's parameters and equations as metadata so a frontend can bind them
  to the generated visual later.
- The semantic path keeps relations, confidence, uncertainties, parameters, and
  behavior descriptions as metadata. It does not execute them as physics or Blender
  keyframes. Keep the browser simulation as the live runtime until validated,
  subject-specific behavior builders are added.
- This is an integration foundation, not universal accurate image-to-model
  automation. Hearts, neurons, organs, and molecules still need specialized builders
  and scientific validation.
App wiring
The uploaded Paper2Lab.zip contains the FastAPI app, but it is outside this
workspace's writable directory. This folder therefore provides the reusable engine
adapter only; it does not edit the ZIP copy or add a route. To integrate it, place
blender_engine inside the app repository (or package it), configure a Blender
executable path, and add an optional export endpoint/background job after
SimulationOrchestrator.from_image. Preserve the existing /diagram/analyze
response so clients without Blender can continue using the current path.