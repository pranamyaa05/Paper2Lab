import {test,expect,type Page} from '@playwright/test';
test.beforeEach(async({page})=>{page.on('pageerror',error=>{throw error;});});
async function open(page:Page,id:string){await page.goto('/reference/#/'+id);const scene=page.getByTestId('core-scene');await expect(scene).toHaveAttribute('data-asset-mode','glb');await expect(scene).toHaveAttribute('data-canvas-id',/.+/);return scene;}

test('DC motor uses calculated speed, keeps its canvas/camera/state on parameter changes and stalls under load',async({page})=>{
 const scene=await open(page,'dc_motor');
 await page.getByRole('button',{name:'Start motor',exact:true}).click();
 await expect.poll(async()=>Number(await scene.getAttribute('data-omega'))).toBeGreaterThan(1);
 const canvasId=await scene.getAttribute('data-canvas-id');
 await page.evaluate(()=>{document.querySelector('canvas')!.dataset.identity='original-canvas';});
 const before=Number(await page.getByTestId('core-workspace').getAttribute('data-model-time'));
 await page.getByLabel('Supply voltage',{exact:true}).fill('9');
 await expect(page.getByTestId('core-workspace')).not.toHaveAttribute('data-model-time','0.0000');
 await expect.poll(async()=>Number(await page.getByTestId('core-workspace').getAttribute('data-model-time'))).toBeGreaterThan(before);
 await expect(scene).toHaveAttribute('data-canvas-id',canvasId!);await expect(page.locator('canvas')).toHaveAttribute('data-identity','original-canvas');
 await page.getByRole('button',{name:'Stop motor',exact:true}).click();
 const angle=await scene.getAttribute('data-rotor-angle'),camera=await scene.getAttribute('data-camera');
 await page.getByLabel('Magnetic field',{exact:true}).fill('.7');
 await expect(scene).toHaveAttribute('data-rotor-angle',angle!);await expect(scene).toHaveAttribute('data-camera',camera!);
 await page.getByLabel('Supply voltage',{exact:true}).fill('1');await page.getByLabel('Resisting load',{exact:true}).fill('.08');
 await page.getByRole('button',{name:'Start motor',exact:true}).click();
 await expect.poll(async()=>Number(await scene.getAttribute('data-omega')),{timeout:10000}).toBe(0);
 await page.getByRole('button',{name:'Stop motor',exact:true}).click();
 await page.getByRole('button',{name:'Reset experiment',exact:true}).click();
 await expect(page.getByLabel('Supply voltage',{exact:true})).toHaveValue('6');
 await scene.screenshot({path:'.local/core-dc-motor.png'});
});

test('circuit wiring and switch match independent Ohm-law results through the actual Vite proxy',async({page,request})=>{
 const scene=await open(page,'electrical_circuit'),canvasId=await scene.getAttribute('data-canvas-id');
 await expect(page.getByTestId('circuit-current')).toContainText('0.0450');
 await page.getByLabel('Circuit topology',{exact:true}).selectOption('parallel');
 await expect(scene).toHaveAttribute('data-topology','parallel');await expect(page.getByTestId('circuit-current')).toContainText('0.1800');
 await page.getByLabel('Resistance R2',{exact:true}).fill('200');
 await expect(page.getByTestId('circuit-current')).toContainText('0.1350');
 const response=await request.post('/api/core-lab/simulations/electrical_circuit/run',{data:{parameters:{mode:'parallel',voltage:9,resistance:100,resistance2:200}}});
 expect(response.ok()).toBeTruthy();expect((await response.json()).summary.current).toBeCloseTo(.135,12);
 await page.getByRole('switch',{name:'Open switch',exact:true}).click();
 await expect(scene).toHaveAttribute('data-switch','open');await expect(page.getByTestId('circuit-current')).toContainText('0.0000');
 await expect(scene).toHaveAttribute('data-canvas-id',canvasId!);
 await page.getByRole('switch',{name:'Close switch',exact:true}).click();
 await scene.screenshot({path:'.local/core-circuit.png'});
});

test('animal cell supports native organelle selection, visibility, explosion, comparison and cached reopening',async({page})=>{
 const scene=await open(page,'animal_cell');await scene.scrollIntoViewIfNeeded();
 await expect(scene).toHaveAttribute('data-hit-nucleus',/.+,.+/);const box=(await scene.boundingBox())!;
 const[x,y]=(await scene.getAttribute('data-hit-nucleus'))!.split(',').map(Number);await page.mouse.click(box.x+x,box.y+y);
 await expect(scene).toHaveAttribute('data-selected','nucleus');await expect(page.getByTestId('core-component-info')).toContainText('chromatin');
 await page.getByLabel('Show Cytoplasm',{exact:true}).uncheck();
 await page.getByRole('button',{name:'Explode organelles',exact:true}).click();await expect(scene).toHaveAttribute('data-exploded','true');
 await page.getByRole('button',{name:'Compare plant and animal cells',exact:true}).click();
 await expect(page.getByTestId('core-scene')).toHaveCount(2);await expect(page.getByRole('table')).toContainText('Chloroplasts');
 await page.getByRole('button',{name:'Close cell comparison',exact:true}).click();
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device');
 await page.locator('header').getByRole('link',{name:'My experiments',exact:true}).click();
 let diagramCalls=0;await page.route('**/api/diagram-lab/**',route=>{diagramCalls++;return route.abort();});await page.route('**/models/core/*.glb',route=>route.abort());
 await page.getByRole('link',{name:'Reopen experiment',exact:true}).click();await page.reload();
 await expect(page.getByTestId('core-scene')).toHaveAttribute('data-asset-mode','glb');await expect(page.getByLabel('Show Cytoplasm',{exact:true})).not.toBeChecked();
 await expect(page.getByRole('button',{name:'Restore cell arrangement',exact:true})).toBeVisible();expect(diagramCalls).toBe(0);
 await page.getByRole('button',{name:'Restore cell arrangement',exact:true}).click();await page.getByTestId('core-scene').screenshot({path:'.local/core-animal-cell.png'});
});

test('plant cell organelles are selectable and the scene remains usable on a phone',async({page})=>{
 const scene=await open(page,'plant_cell');
 await page.getByRole('button',{name:'Chloroplast 1',exact:true}).click();await expect(page.getByTestId('core-component-info')).toContainText('thylakoids');
 await page.getByLabel('Show Central vacuole',{exact:true}).uncheck();await page.getByLabel('Show Central vacuole',{exact:true}).check();
 await scene.getByRole('button',{name:'Reset camera',exact:true}).click();await page.waitForTimeout(800);await scene.screenshot({path:'.local/core-plant-cell.png'});
 await page.setViewportSize({width:390,height:844});await expect(scene).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1)).toBeTruthy();
});

test('reviewed motor upload reaches the scientific core workspace and server save/reopen',async({page})=>{
 await page.goto('/reference/');await page.getByRole('button',{name:'Upload a diagram',exact:true}).click();
 await page.getByRole('button',{name:'Use DC motor diagram',exact:true}).click();await page.getByRole('button',{name:'Find my experiment',exact:true}).click();
 await expect(page.locator('.analysis-result')).toContainText('Compatible model found');await page.getByRole('button',{name:'Open interactive laboratory',exact:true}).click();
 await expect(page.getByTestId('core-scene')).toHaveAttribute('data-asset-mode','glb');await expect(page.getByTestId('diagram-render-status')).toHaveText('Loaded from the model library');
 await page.getByLabel('Supply voltage',{exact:true}).fill('8');await page.getByRole('button',{name:'Save Experiment',exact:true}).click();
 await expect(page.locator('.diagram-save-notice')).toContainText('and server');
 await page.reload();await expect(page.getByLabel('Supply voltage',{exact:true})).toHaveValue('8');
});

test('legacy parameter updates keep the visible canvas, camera, timeline and document during delayed FastAPI calculation',async({page})=>{
 await page.goto('/reference/#/pendulum');const scene=page.getByTestId('science-scene');await expect(scene).toBeVisible();
 await page.getByLabel('Experiment timeline').fill('5');
 await scene.scrollIntoViewIfNeeded();const box=(await scene.boundingBox())!;await page.mouse.move(box.x+box.width*.8,box.y+box.height*.75);await page.mouse.down();await page.mouse.move(box.x+box.width*.7,box.y+box.height*.72,{steps:12});await page.mouse.up();
 await page.waitForTimeout(800);
 const canvasId=await scene.getAttribute('data-canvas-id'),camera=await scene.getAttribute('data-camera');
 await page.evaluate(()=>{document.querySelector('canvas')!.dataset.identity='stable';document.body.dataset.identity='same-document';});
 await page.route('**/api/simulations/pendulum/run',async route=>{const response=await route.fetch();await new Promise(resolve=>setTimeout(resolve,650));await route.fulfill({response});});
 await page.getByLabel('Bob mass',{exact:true}).fill('2');
 await expect(page.getByTestId('backend-status')).toContainText('last confirmed result');await expect(scene).toBeVisible();
 await expect(page.locator('canvas')).toHaveAttribute('data-identity','stable');await expect(page.getByLabel('Experiment timeline')).toHaveValue('5');
 await expect(scene).toHaveAttribute('data-canvas-id',canvasId!);await expect(page.locator('body')).toHaveAttribute('data-identity','same-document');
 await expect(page.getByTestId('backend-status')).not.toContainText('last confirmed result');
 // Orbit damping may finish its last few millimeters; a camera reset moves several world units.
 const after=(await scene.getAttribute('data-camera'))!.split(',').map(Number),before=camera!.split(',').map(Number);
 expect(Math.hypot(...after.map((v,i)=>v-before[i]))).toBeLessThan(.02);
});

test('a missing core GLB explicitly falls back to selectable Three.js geometry with a working motor solver',async({page})=>{
 await page.route('**/models/core/dc_motor-*.glb',route=>route.fulfill({status:404,body:'Deliberate unavailable asset test'}));
 await page.goto('/reference/#/dc_motor');const scene=page.getByTestId('core-scene');
 await expect(scene).toHaveAttribute('data-asset-mode','procedural');await expect(scene).toContainText('Three.js teaching fallback');
 await page.getByRole('button',{name:'Rotor / armature',exact:true}).click();await expect(page.getByTestId('core-component-info')).toContainText('Torque');
 await page.getByRole('button',{name:'Start motor',exact:true}).click();await expect.poll(async()=>Number(await scene.getAttribute('data-omega'))).toBeGreaterThan(1);
 await page.getByRole('button',{name:'Stop motor',exact:true}).click();
});
