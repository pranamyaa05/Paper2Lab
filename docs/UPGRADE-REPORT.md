# Scientific laboratory upgrade report

## Implemented

The existing application and its optional cloud interfaces were retained. The audit is in `LAB-UPGRADE.md`.

- Native raycast/pointer-capture dragging sets and releases a signed pendulum initial angle. Precise controls add initial angular velocity; a protractor, calibrated ruler, stopwatch, angular-velocity graph and energy graphs make the model inspectable.
- A loaded pipette can be dragged above the beaker and dispensed. Alignment, loaded amount and beaker capacity are checked. The same validated dose operation drives chemical equivalents, total volume, hydrogen/hydroxide concentrations, pH, indicator appearance, liquid level and the digital meter. Keyboard and precise-button alternatives remain available.
- Named neuron structures are selectable, the axon probe reads local potential/recovery, and stimulus strength, duration, location and paired-pulse spacing affect the differential equations. Segment and myelin-overlay colors follow calculated spatial state; no travelling decorative particle represents an impulse.
- Plotly scientific graphs provide hovering, zoom, pan, reset, PNG download, saved overlays, graph-to-scene seeking, and cursor synchronization. CSV includes all 24 axon potential and recovery columns.
- One-variable what-if mode holds other scientific inputs fixed. Side-by-side scenes/graphs share a model cursor. The notebook records parameters, selected numerical snapshots, probe/cursor, model version and an action journal. Students can undo, restore, branch, or replay recorded actions.
- Reusable PBR materials, a bench environment, measuring cylinder, reagent bottles, local reflection lighting, named objects, smooth camera focus and on-demand rendering improve the existing scenes. Procedural apparatus remains functional if optional GLBs are unavailable.

## Scientific engines

`backend/models/pendulum.py`, `chemistry.py`, and `neuron.py` are independent deterministic modules. Compatibility exports keep the existing FastAPI imports and endpoints working. A bounded 12-run backend cache avoids repeatedly integrating identical requests.

The pendulum uses the nonlinear damped equation with signed angle and initial angular velocity; SciPy RK45 and browser RK4 are cross-checked. The undamped small-angle reference includes both initial conditions. Chemistry solves dilute HCl/NaOH charge balance with water autoionization. The spatial neuron uses 24 FitzHugh–Nagumo compartments, sealed boundaries, an adjustable three-compartment current injection and pulse-boundary splitting in both solvers. Display interpolation and discrete chemical replay are tested separately.

No LLM calculates experimental results. Model equations, variable definitions, units, assumptions, calculated values and limitations are visible in the evidence panel and API registry.

## Dependencies and assets

Added runtime dependency: `plotly.js-basic-dist-min`. Added development tools: `@types/plotly.js`, `@gltf-transform/core`, `@gltf-transform/functions`, and `@gltf-transform/extensions`. Recharts was removed after the graph migration passed its browser flows. No database, authentication service, physics engine, external HDR download or postprocessing stack was added.

Blender was **not installed**. No Blender-generated GLB is claimed or advertised by the shipped empty manifest. `scripts/blender/generate_lab.py` provides seven exports: beaker, pipette, dropper, measuring cylinder, workbench, reagent container and neuron. `scripts/optimize-assets.mjs` deduplicates/welds/prunes GLBs while preserving and checking selectable names/hierarchy. The kit is integrated through a cached loader with instance materials and procedural fallback. The active dispensing tool is the pipette; the dropper is a reusable optional kit asset.

The optimizer was executed on an explicitly labeled triangle fixture under `.local/asset-test/`; that fixture is not a production or Blender asset. Blender exporter syntax was compiled successfully, but Blender execution and visual validation require the actual application. See `scripts/blender/README.md`.

## Executed checks

- **55 Pytest tests:** independent period references, signed release symmetry, starting-velocity energy/reference behavior, conservation/dissipation, chemical equivalence/dilution/reversibility, ion-product consistency, resting equilibrium, excitation/recovery, duration/location changes, spatial probe consistency, parameter bounds, upload validation, provider stubs and graceful service fallback.
- **19 Vitest tests:** browser scientific models, monotonic playback, spatial/discrete sampling, drag-angle/alignment math, and agreement with nine independent Python/SciPy reference cases.
- **13 distinct Playwright flows passed:** the six preserved MVP flows plus native bob and pipette drags, measured dosing/undo, neuron structure/probe interactions, what-if/side-by-side/replay, actual Plotly zoom and point seeking, missing/invalid GLBs, and keyboard dosing with all API calls unavailable. Targeted checks were rerun after final interaction refinements.
- **Production build passed:** TypeScript and Vite generated the single-origin deployable application.
- **Production FastAPI/browser smoke passed:** all three actual WebGL canvases, playback, Plotly cursor synchronization, runtime invariants, extended spatial neuron API, written tutor fallback, direct route changes and mobile overflow; no page errors.
- **Asset optimizer fixture passed** and **Blender script Python syntax passed**. Docker build, Blender execution and live AWS/ElevenLabs calls were not performed.

The isolated QA servers used ports 5174, 8002 and 8003 because an existing app was already using 5173/8000. Existing user servers were preserved. Restart an existing app after this upgrade so its backend loads the extended parameter schemas.

## Performance observations

Measured in headless Chromium with nine timed default solves after a warm-up: median pendulum solve **0.8 ms** (24-second trajectory), neuron solve **8.3 ms** (100 model-time units, 24 compartments), and initial chemistry calculation below the browser timer's 0.1 ms measurement granularity. These are baseline solves in the test environment, not guarantees for every device or parameter history.

After one second of initial settling, the observed additional frames over a 700 ms idle window were 0 for pendulum, 3 for chemistry, and 0 for neuron. Initial data/reflection delivery can still invalidate a frame. This checks on-demand behavior; it is not a physical-laptop FPS benchmark. WebGL last-pass counters can include offscreen shadow passes and are not reported as total-scene draw counts.

Models run on parameter changes, not animation frames. The workspace publishes playback at roughly 30 Hz, interpolates precomputed numerical state, and updates Plotly's cursor separately at at most 10 Hz without replacing plot data or losing zoom. Static dendrite geometry is memoized. GLBs, graph code and 3D code are cached/lazy loaded; canvas DPR is capped at 1.5.

The initial JavaScript bundle is approximately 434 kB minified / 140 kB gzip. Lazy chunks are approximately 1,054 kB / 292 kB gzip for 3D and 1,218 kB / 406 kB gzip for Plotly basic. Vite reports the Plotly chunk-size advisory. No numerical accuracy or graph capability was removed to hide that advisory.

## Remaining limitations

- Blender-generated assets still need to be generated, optimized and visually inspected with Blender installed. The current application uses working procedural apparatus.
- Apparatus dragging is kinematic; collisions, slack strings, fluid dynamics, spatial chemical mixing and detailed biological saltatory conduction are not modeled. The neuron is dimensionless; the myelin option is only an effective-coupling approximation. Chemistry is limited to the documented dilute strong acid/base range.
- Action replay reconstructs the recorded sequence at a readable presentation cadence, then plays its calculated final trajectory. It does not reproduce original mouse timing. Notebook persistence is browser-local, with nine runs and 40 actions per run.
- Bedrock/S3/ElevenLabs interfaces remain optional. No live credentials were available, and open-ended voice remains request/response guidance rather than a full-duplex agent. No cloud deployment or MCP server was added; the typed experiment APIs remain available for future MCP tools.
- The production container definition is retained, but the container itself was not Docker-built in this environment.
