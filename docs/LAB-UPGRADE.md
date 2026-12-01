# Laboratory upgrade audit and implementation plan

## Audit

- Preserve the React/Vite routes, Paper2Lab styling, prediction questions, notebook, upload flow and optional AWS/ElevenLabs interfaces.
- The existing pendulum uses nonlinear numerical integration, chemistry uses strong-ion charge balance including water, and the neuron uses a coupled FitzHugh–Nagumo system. These are real calculations; no arbitrary or LLM-generated numerical results were found. Preserve their independent SciPy and browser reference tests.
- Scene state already follows calculated trajectories. The falling droplet is a presentation effect, not a fluid-dynamics calculation; retain that distinction. Current controls mostly change parameters through buttons and sliders, with no apparatus dragging or selectable structures.
- Missing scientific inputs: initial angular velocity, stimulus duration and stimulus location. Missing instruments: ruler, protractor, adjustable axon probe and angular-velocity plot.
- Current geometry is procedural, including glassware and neuron anatomy. No GLB assets or Blender executable were found. Preserve procedural rendering while adding reusable materials, named objects and an optional Blender → GLB → glTF Transform pipeline.
- Current graphs use Recharts and offer hovering/overlays but no scientific zoom/pan or graph-to-scene seeking. Replacing only the graph component with Plotly is justified by the requested capabilities.
- Playback rerenders the workspace every frame. Numerical models are memoized already; improve interpolation, cap UI playback updates, keep graph data separate from cursor updates and render idle canvases on demand.

## Priorities

1. Extend validated scientific parameters in both engines, split Python models into independent modules without changing imports/endpoints, and test new initial conditions, durations and stimulus positions.
2. Add a shared apparatus state and action journal. Connect both accessible controls and raycast interactions to the same measured dosing/initial-condition operations.
3. Implement drag/release pendulum, draggable loaded pipette with alignment checks, selectable neuron anatomy, and a movable axon probe. Add real measurement instruments and a richer bench environment.
4. Replace the graph renderer with lazy-loaded Plotly: hover measurements, zoom/pan, saved overlays, angular velocity, graph seeking and synchronized cursors. Add side-by-side run comparison and action replay/restore.
5. Supply named, low-poly Blender asset generation and glTF Transform optimization scripts, with cached optional GLB loading and tested missing-asset fallbacks.
6. Run scientific tests, parity tests, production builds, direct-manipulation browser flows, graph synchronization, reset, comparison and asset-fallback tests. Report measurements and unavailable tooling accurately.
