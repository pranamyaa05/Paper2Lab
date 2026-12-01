# NIH discovery and immediate model loading

1 December 2026, branch `dev`. Implemented and tested locally. No new AI requests, paid calls, AWS provisioning, push, merge or deployment.

The actual brain, urinary-system and heart images uploaded by the student now reach the React Three Fiber viewer. A newly imported licensed NIH brain model was downloaded, validated, attached to the current experiment, rendered, saved, reopened and reused for the next upload. No GLB was added to the frontend source directory.

## Exact causes fixed

The saved brain analysis identified `brain`, `human`, region `central nervous system`, with labels `cerebrum`, `cerebellum`, `brainstem`. The old provider built the search phrase **human brain central nervous system**; matching also rejected that broader region. Even after retrieval, an arbitrary 50% exact mesh-label threshold blocked the atlas because its individual source parts use different names.

The actual urinary-system analysis identified six structures: left/right kidneys, left/right ureters, urinary bladder and urethra. A valid right-kidney source was rejected because most diagram labels were absent. The previous importer only indexed assets and asked the student to retry; it did not attach and show the selected GLB. The flat image was also the default fallback view.

## Resulting behavior and code

- `backend/scientific_assets/anatomy.py:search_variants()` extracts canonical primary organ and species independently. Brain queries are **brain**, **human brain**, **cerebrum**; kidney queries are **kidney**, **human kidney**, **kidneys**. Region and component labels are not appended. CNS is accepted as a broader region containing the brain; urinary-system context can use a clearly partial kidney reference.
- `anatomy.py:rank()` separates verified anatomical identity from label coverage. Organ/species/region/side/sex/condition and license checks still reject incompatible sources. Coverage ranks suitable references but is not a minimum-percentage gate. Unavailable or ambiguous labels stay unmapped; a source reference does not gain fabricated textbook mesh groups.
- `biology.py:retrieve_biology()` searches persistent assets first, then invokes the existing NIH adapter. `nih_provider.py:discover_assets()` tries short variants, canonicalizes/deduplicates entry IDs, records outcomes/origins and prioritizes approved references within a bounded metadata-candidate budget.
- Search remains best effort. The current [NIH search page](https://3d.nih.gov/discover?q=brain&sort=relevant) can return client-rendered HTML without model links. The code returns an external-reference/unavailable outcome rather than asserting that no models exist. The successful automatic sources below came from **approved entry hints verified against NIH metadata**, not fabricated public-search results. The [NIH FAQ](https://3d.nih.gov/faqs) does not establish a stable general search API; no private/authenticated endpoint was used.
- `http.py:get()` and `nih.py` bound source requests and check elapsed streaming time: public search uses an 8-second request budget, metadata 12 seconds, and GLB downloads 60 seconds. Source delays can still require explicit selection/retry; no provider request is automatically repeated. At most two metadata candidates are inspected per provider call.
- `nih.py:parse_reference()` accepts numeric IDs, `3DPX-...` IDs and HTTPS NIH entry URLs, including a validated version parameter. Other hosts, credentials, private paths, malformed ports and unsupported queries are rejected. `GET /api/scientific-assets/nih/entry?reference=...` returns verified metadata and listed GLB files.
- `backend/diagram_lab/api.py:import_model()` adds **POST `/api/diagram-lab/jobs/{id}/import-model`**, with the owning job's bearer token and `{reference, file_id}`. It uses the existing NIH downloader, license checks, GLB validation, mesh-name inspection and content-hash storage. It checks compatibility before download and attaches the selected registered asset immediately.
- `Pipeline.process()` honors that explicit asset selection and uses the existing saved analysis. Manual model import never invokes Gemini. Fresh matching uploads can reuse the imported asset from `ScientificAssetRegistry`.
- `src/components/NIHModelImporter.tsx` supplies candidate inspection and the ID/URL importer, metadata/attribution/license display, file selection and **Import and display 3D model**. It is available during selection and under **Change NIH 3D model** in a loaded experiment. `BiologyDiscovery.tsx` forwards to this shared importer.
- `Upload.tsx` and `DiagramWorkspace.tsx` update the current experiment immediately after import. `GeneratedScene.tsx` and `lab/FrameReady.tsx` reset loading/selection and acknowledge a completed frame for the new asset without remounting the canvas. `ScientificSource.tsx` identifies partial-reference scope and missing diagram labels.
- Model selection appears before fallback. **Use optional 2.5D diagram view** explicitly opens the tilted original image; that choice is persisted in validated view state. It is never labeled a real 3D reconstruction.

## Actual model and upload evidence

All three original image files were copied privately into an isolated test environment. Their bytes were checked against the original upload hashes, and their historical real Gemini analyses were reused by exact hash. AI recognition was disabled in the test server. These are **actual student uploads**, not the earlier synthetic diagram fixtures. No fresh image-recognition accuracy claim is made.

| Actual image / action | Source | Verified outcome |
| --- | --- | --- |
| Brain, automatic reference | [NIH 20960 v2](https://3d.nih.gov/entries/20960), `nih-20960-2104502-v2` | Downloaded via verified approved-entry hint; 283 real meshes plus assembly group. Rendered despite **0/3** exact textbook-label bindings. Original source GLB 11,977,312 bytes; normalized cached GLB **11,972,252 bytes**. |
| New brain imported by URL | [NIH 20959 v2](https://3d.nih.gov/entries/20959), `nih-20959-2104501-v2` | **CC BY 4.0**, female human reference brain, source file `3d-vh-f-allen-brain.glb`, 11,977,884 bytes. Newly imported through the UI; normalized GLB **11,972,820 bytes**. Replaced the current model immediately in the same canvas. |
| Same brain uploaded again | Same newly imported 20959 asset | Exact recognition cache reused; asset selected from the persistent registry, `discovery_called: false`. Save/reopen also retained that source. |
| Kidneys / urinary system | [NIH 21002 v2](https://3d.nih.gov/entries/21002), `nih-21002-2111035-v2` | **CC BY 4.0**, dynamically downloaded right-kidney reference; 24 source meshes plus assembly, cached GLB **1,542,604 bytes**. Right Kidney selectable; Left Kidney, both ureters, bladder and urethra unavailable. **This is not a complete urinary-system model.** |
| Heart | [NIH 21000 v2](https://3d.nih.gov/entries/21000), existing `nih-hra-heart-male-v2` | Existing licensed heart reused and rendered; chamber selection works. Four of eight actual diagram labels bind; missing vessels remain unavailable. GLB **4,071,500 bytes**. |

For the newly imported female brain, the browser fetched:

```text
/api/diagram-lab/assets/944c6ee8a84c2d3b095651676f43a34075799f86a392ad98b2ae525cfbe7a48e.glb
```

The downloaded browser bytes had the `glTF` signature and the expected SHA-256. The server file resides under the isolated backend data directory's `assets/` folder. A SHA-256 scan found **zero matching GLBs under `public/models/`**. The browser confirmed the canvas ID stayed unchanged across import and the new asset reached a completed rendered frame.

[Machine-readable evidence](evidence/nih-import-results.json) includes source versions, licenses, public download routes/file IDs, cached byte sizes, server/browser hash checks, actual image hashes, query outcomes, origin (`approved_entry_hint`, `manual_import`, persistent registry), coverage and missing bindings. Private images and access tokens are not included.

Screenshots: [imported brain](screenshots/nih-import-brain.png), [partial kidney reference](screenshots/nih-import-kidney.png), [heart](screenshots/nih-import-heart.png).

## Validation

- Backend: **188 passed** with `python -m pytest backend/tests -q`.
- Frontend units: **61 passed**, 12 files, with `npm test -- --reporter=dot`.
- Actual-upload browser suite: **3 passed**, covering brain URL import, immediate replacement, hash verification, canvas preservation, save/reopen, future cache reuse, urinary-system partial scope, rejection of an unrelated brain import into that kidney experiment, and heart selection.
- Optional fallback browser test: **1 passed**, confirming selection before approximation, original-image tilt/zoom, saved reopening and rejection of an unrelated imported organ.
- Original-lab browser regression: **13 passed**, covering all seven original labs, calculated controls, canvas continuity, cell selection, chemistry, neuron and mobile views.
- Production TypeScript/Vite build passed. Existing Plotly chunk-size warning remains.

There were two validation corrections: an early browser assertion looked for the NIH ID in visible attribution text instead of the source link's URL; the import itself had succeeded. A cold-source run also exceeded the UI wait before retrieval completed, exposing the need for bounded source requests. Both are recorded rather than treated as successful initial test runs. The final actual-upload run reused the completed reference download while still importing the new female-brain model into a cache where it was absent. No successful NIH result or rendering was mocked.

Tests added/updated: `backend/tests/test_nih_import.py`, captured metadata fixtures `nih-brain-asset.json` / `nih-kidney-asset.json` (no GLB bytes), the query-count assertion in `test_biology_discovery.py`, `tests/e2e/nih-import.spec.ts`, and the optional-fallback scenario in `biology-discovery.spec.ts`.

For the normal website use `npm run lab` and **http://127.0.0.1:5173**. Existing saved fallback experiments can use **Retry asset matching** or import an entry directly. The actual-upload browser suite is explicitly gated by `PAPER2LAB_ACTUAL_UPLOADS=true` and requires the private originals/exact-image cache in the isolated test environment; ordinary tests do not make uncontrolled NIH or AI calls.

Remaining scope: general NIH search is not fully automatic or guaranteed; source availability/license/format limits still apply. Atlas reference anatomy is not image-specific reconstruction. Fine textbook structures may lack independently selectable meshes, and the urinary-system example still lacks a complete multi-organ model. Original scientific equations and existing experiments were preserved.
