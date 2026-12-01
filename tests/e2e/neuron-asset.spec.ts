import {test,expect} from '@playwright/test';

test.beforeEach(async({page})=>{page.on('pageerror',error=>{throw error;});});

test('real Blender GLB is loaded; continuous axon activity and native probe selection follow the calculated state',async({page,request})=>{
  const manifest=await (await request.get('/models/manifest.json')).json();
  expect(manifest.generator).toContain('Blender 5.3.0');
  const response=await request.get(manifest.assets.neuron);
  expect(response.status()).toBe(200);
  const bytes=await response.body();expect(bytes.length).toBeGreaterThan(1000000);expect(bytes.subarray(0,4).toString()).toBe('glTF');
  await page.goto('/reference/#/neuron');const scene=page.getByTestId('science-scene');
  await expect(scene).toHaveAttribute('data-asset-mode','glb');
  await expect(scene).toHaveAttribute('data-neuron-textured-meshes',/\d/);
  expect(Number(await scene.getAttribute('data-neuron-textured-meshes'))).toBeGreaterThan(10);
  await expect(scene).toHaveAttribute('data-activity-shaders','5');
  const rest=Number(await scene.getAttribute('data-activity-at-probe'));
  await page.getByLabel('Experiment timeline').fill('15');
  await expect(scene).toHaveAttribute('data-activity-time','15');
  await expect.poll(async()=>Number(await scene.getAttribute('data-activity-at-probe'))).toBeGreaterThan(rest+1);
  await expect(page.getByTestId('scientific-chart')).toHaveAttribute('data-cursor','15');
  await scene.scrollIntoViewIfNeeded();await expect(scene).toHaveAttribute('data-axon16',/\d/);
  const rect=(await scene.boundingBox())!,[x,y]=(await scene.getAttribute('data-axon16'))!.split(',').map(Number);
  await page.mouse.click(rect.x+x,rect.y+y);
  await expect.poll(async()=>Number(await page.getByLabel('Axon probe position',{exact:true}).inputValue())).toBeGreaterThan(14);
  const probe=Number(await page.getByLabel('Axon probe position',{exact:true}).inputValue());
  await expect(page.locator('.chart-legend')).toContainText(`Probe ${probe}`);
  await page.getByLabel('Stimulus duration',{exact:true}).fill('3');
  await expect(page.getByLabel('Stimulus duration',{exact:true})).toHaveValue('3');
  await page.getByRole('switch',{name:'Myelin coupling proxy'}).click();
  await expect(page.getByRole('switch',{name:'Myelin coupling proxy'})).toHaveAttribute('aria-checked','false');
  await expect(scene).toHaveAttribute('data-asset-mode','glb');
});

test('cell, lamellar and synaptic inspections use smooth camera focus and actual authored anatomy',async({page})=>{
  await page.goto('/reference/#/neuron');const scene=page.getByTestId('science-scene');
  await expect(scene).toHaveAttribute('data-asset-mode','glb');
  await page.getByRole('button',{name:'Cell cutaway',exact:true}).click();
  await expect(scene).toHaveAttribute('data-neuron-view','cutaway');
  await page.getByRole('button',{name:'Myelin layers',exact:true}).click();
  await expect(page.getByRole('button',{name:'Focus cell',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Node of Ranvier',exact:true}).click();
  await expect(page.locator('.anatomy-description')).toContainText('exposed gap');
  await page.getByRole('button',{name:'Synapse close-up',exact:true}).click();
  await expect(scene).toHaveAttribute('data-neuron-view','synapse');
  await expect(page.locator('.neuron-exhibit-note')).toContainText('vesicles');
  await page.getByRole('button',{name:'Anatomy',exact:true}).click();
  await expect(scene).toHaveAttribute('data-neuron-view','anatomy');
  await page.getByRole('button',{name:'Reset camera',exact:true}).click();
  await expect(scene).toHaveAttribute('data-asset-mode','glb');
});

test('an unavailable neuron asset is reported without showing the old primitive model',async({page})=>{
  await page.route('**/models/neuron.glb',route=>route.fulfill({status:404,body:'Deliberate missing asset test'}));
  await page.goto('/reference/#/neuron');const scene=page.getByTestId('science-scene');
  await expect(scene).toHaveAttribute('data-asset-mode','fallback');
  await expect(page.locator('.neuron-asset-notice')).toContainText('Anatomical asset unavailable');
  await expect(scene).not.toHaveAttribute('data-neuron-meshes',/\d/);
  await page.getByRole('button',{name:'Single impulse',exact:true}).click();
  await expect(page.locator('.model-observation')).toContainText('A travelling excitation emerged');
});
