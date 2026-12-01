import {test,expect,type Page} from '@playwright/test';
import fs from 'node:fs';
test.beforeEach(async({page})=>{page.on('pageerror',error=>{throw error;});});
async function upload(page:Page,name:string){await page.goto('/reference/');await page.getByRole('button',{name:'Upload a diagram',exact:true}).click();await page.getByRole('button',{name:`Use ${name} diagram`,exact:true}).click();await page.getByRole('button',{name:'Find my experiment',exact:true}).click();await expect(page.locator('.analysis-result')).toBeVisible({timeout:45000});await page.getByRole('button',{name:'Open interactive laboratory',exact:true}).click();}

test('licensed NIH source heart renders named anatomy, educational flow and cached reopening',async({page})=>{
 await page.goto('/reference/#/sources');await page.getByRole('button',{name:'Open Human Reference Atlas heart',exact:true}).click();
 const scene=page.getByTestId('generated-scene');await expect(scene).toHaveAttribute('data-asset-mode','glb');await expect(page.getByTestId('diagram-render-status')).toHaveText('Retrieved scientific model rendered');
 await expect(page.getByTestId('scientific-source')).toContainText('CC-BY-4.0');
 await page.getByRole('button',{name:'Mitral valve',exact:true}).click();await expect(scene).toHaveAttribute('data-selected','VH_M_mitral_valve');await expect(page.locator('.diagram-guide')).toContainText('left atrium');
 const identity=await scene.getAttribute('data-canvas-id');await page.getByRole('button',{name:'Start educational flow',exact:true}).click();await expect(scene).toHaveAttribute('data-process','educational-flow');await page.getByRole('button',{name:'Next flow step',exact:true}).click();await expect(page.getByTestId('biological-process-step')).toContainText('tricuspid');
 await page.getByRole('button',{name:'Pause educational flow',exact:true}).click();await page.getByRole('button',{name:'Inspect valves',exact:true}).click();await expect(page.getByLabel('Show Left ventricle',{exact:true})).not.toBeChecked();
 await page.getByRole('button',{name:'Explode components',exact:true}).click();await expect(scene).toHaveAttribute('data-exploded','true');await expect(scene).toHaveAttribute('data-canvas-id',identity!);
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device');
 await page.route('**/models/scientific/*.glb',r=>r.abort());await page.route('**/api/diagram-lab/**',r=>r.abort());await page.reload();await expect(scene).toHaveAttribute('data-asset-mode','glb');await expect(scene).toHaveAttribute('data-exploded','true');
 await page.getByRole('button',{name:'Restore assembly',exact:true}).click();await page.getByRole('button',{name:'Show all components',exact:true}).click();await page.getByRole('button',{name:'Reset generated scene',exact:true}).click();await page.waitForTimeout(1000);await scene.screenshot({path:'docs/screenshots/retrieved-heart.png'});
});

test('water upload uses actual cached PubChem coordinates, bonds, selection and calculations',async({page,request})=>{
 const response=await request.get('/api/scientific-assets/molecules?name=water');expect(response.ok()).toBeTruthy();const body=await response.json();expect(body.asset.molecular_data.cid).toBe(962);expect(body.asset.molecular_data.atoms).toHaveLength(3);expect(body.asset.molecular_data.bonds.map((b:{order:number})=>b.order)).toEqual([1,1]);expect(body.asset.molecular_data.coordinate_dimension).toBe(3);
 await upload(page,'Water molecule');await expect(page.getByTestId('diagram-render-status')).toHaveText('Retrieved scientific model rendered');const scene=page.getByTestId('generated-scene');
 await page.getByRole('button',{name:'O1 · Oxygen',exact:true}).click();await expect(scene).toHaveAttribute('data-selected','atom_1');await expect(page.locator('.diagram-guide')).toContainText('Atomic number 8');
 const identity=await scene.getAttribute('data-canvas-id');await page.getByLabel('Molecular display',{exact:true}).selectOption('space_filling');await expect(scene).toHaveAttribute('data-molecule-style','space_filling');await expect(scene).toHaveAttribute('data-canvas-id',identity!);
 await page.getByLabel('Solute mass (g)',{exact:true}).fill('18.015');await page.getByLabel('Final solution volume (mL)',{exact:true}).fill('500');await expect(page.getByTestId('concentration-result')).toContainText('2.0000 mol/L');
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device and server');
 await page.route('**/api/diagram-lab/**',r=>r.abort());await page.route('**/api/scientific-assets/**',r=>r.abort());await page.reload();await expect(page.getByLabel('Molecular display',{exact:true})).toHaveValue('space_filling');await expect(page.getByTestId('scientific-source')).toContainText('PubChem CID 962');await scene.screenshot({path:'docs/screenshots/pubchem-water.png'});
});

test('circuit upload reuses compatible apparatus and binds actual calculated parameters',async({page,request})=>{
 await upload(page,'Electrical circuit');await expect(page.getByTestId('diagram-render-status')).toHaveText('Loaded from the model library');const scene=page.getByTestId('core-scene');await expect(scene).toHaveAttribute('data-asset-mode','glb');const id=await scene.getAttribute('data-canvas-id');
 await page.getByLabel('Circuit topology',{exact:true}).selectOption('parallel');await page.getByLabel('Resistance R2',{exact:true}).fill('200');await expect(page.getByTestId('circuit-current')).toContainText('0.1350');await expect(scene).toHaveAttribute('data-canvas-id',id!);
 const result=await request.post('/api/core-lab/simulations/electrical_circuit/run',{data:{parameters:{mode:'parallel',voltage:9,resistance:100,resistance2:200}}});expect((await result.json()).summary.current).toBeCloseTo(.135,12);
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device and server');await page.route('**/api/diagram-lab/**',r=>r.abort());await page.reload();await expect(page.getByTestId('circuit-current')).toContainText('0.1350');await scene.screenshot({path:'docs/screenshots/retrieved-circuit.png'});
});

test('the original real heart upload uses licensed retrieval without another Gemini call',async({page})=>{
 test.skip(process.env.PAPER2LAB_LIVE_VERIFICATION!=='true'||!fs.existsSync('.local/generic-live/heart-upload.png'),'Private original image is required for live upload evidence');
 await page.goto('/reference/');await page.getByRole('button',{name:'Upload a diagram',exact:true}).click();await page.locator('input[type=file]').setInputFiles('.local/generic-live/heart-upload.png');await page.getByRole('button',{name:'Find my experiment',exact:true}).click();await expect(page.locator('.analysis-result')).toContainText('Exact-image analysis cache hit',{timeout:45000});await page.getByRole('button',{name:'Open interactive laboratory',exact:true}).click();await expect(page.getByTestId('generated-scene')).toHaveAttribute('data-asset-mode','glb');await expect(page.getByTestId('scientific-source')).toContainText('Human Reference Atlas');await page.getByRole('button',{name:'Aortic valve',exact:true}).click();await expect(page.getByTestId('generated-scene')).toHaveAttribute('data-selected','VH_M_aortic_valve');
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device and server');await page.route('**/api/diagram-lab/**',r=>r.abort());await page.reload();await expect(page.getByTestId('generated-scene')).toHaveAttribute('data-asset-mode','glb');
});
