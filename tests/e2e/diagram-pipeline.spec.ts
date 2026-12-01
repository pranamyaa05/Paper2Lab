import {test,expect,type Page} from '@playwright/test';
test.beforeEach(async({page})=>{page.on('pageerror',error=>{throw error;});});

async function uploadSample(page:Page,name:string){
 await page.goto('/reference/');
 await page.getByRole('button',{name:'Upload a diagram',exact:true}).click();
 await page.getByRole('button',{name:`Use ${name} diagram`,exact:true}).click();
 await page.getByRole('button',{name:'Find my experiment',exact:true}).click();
 // A cold local Blender export is asynchronous and can exceed the UI's
 // default five-second assertion window on a laptop.
 await expect(page.locator('.analysis-result')).toContainText('Reviewed sample diagram',{timeout:45000});
 await page.getByRole('button',{name:'Open interactive laboratory',exact:true}).click();
}

test('upload → scientific library model → parameter calculation → save → reopen with no diagram API calls',async({page})=>{
 await uploadSample(page,'Simple pendulum');
 await expect(page.getByTestId('diagram-render-status')).toHaveText('Loaded from the model library');
 await expect(page.getByLabel('String length',{exact:true})).toHaveValue('1.5');
 const period=page.locator('.reading').filter({hasText:'Measured period'}).locator('strong');const original=await period.innerText();
 await page.getByLabel('String length',{exact:true}).fill('2');
 await expect(period).not.toHaveText(original);
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();
 await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device');
 await page.getByRole('link',{name:'My Experiments',exact:true}).click();
 await expect(page.getByRole('link',{name:'Reopen experiment',exact:true})).toBeVisible();
 let generationCalls=0;await page.route('**/api/diagram-lab/**',route=>{generationCalls++;return route.abort();});
 await page.getByRole('link',{name:'Reopen experiment',exact:true}).click();
 await expect(page.getByLabel('String length',{exact:true})).toHaveValue('2');
 await page.reload();
 await expect(page.getByTestId('diagram-render-status')).toHaveText('Loaded from the model library');
 await expect(page.getByLabel('String length',{exact:true})).toHaveValue('2');
 expect(generationCalls).toBe(0);
 await page.screenshot({path:'.local/diagram-pendulum-reopened.png',fullPage:true});
});

test('uploaded neuron binds the actual shared GLB and reopens from the device asset cache',async({page})=>{
 await uploadSample(page,'Myelinated neuron');
 await expect(page.getByTestId('science-scene')).toHaveAttribute('data-asset-mode','glb');
 await expect(page.getByTestId('diagram-render-status')).toHaveText('Loaded from the model library');
 await page.getByLabel('Experiment timeline').fill('15');
 await expect(page.getByTestId('scientific-chart')).toHaveAttribute('data-cursor','15');
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();
 await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device');
 await page.route('**/api/diagram-lab/**',route=>route.abort());
 await page.reload();
 await expect(page.getByTestId('science-scene')).toHaveAttribute('data-asset-mode','glb');
 await expect(page.getByTestId('diagram-render-status')).toHaveText('Loaded from the model library');
 await page.getByTestId('science-scene').screenshot({path:'.local/diagram-neuron-rendered.png'});
});

test('an uploaded molecular diagram creates selectable true 3D geometry and an honest structural guide',async({page})=>{
 await uploadSample(page,'Water molecule');
 await expect(page.getByTestId('diagram-render-status')).toHaveText('Retrieved scientific model rendered');
 const scene=page.getByTestId('generated-scene');await expect(scene).toHaveAttribute('data-render-kind',/glb|mesh_scene/);
 await scene.scrollIntoViewIfNeeded();await expect(scene).toHaveAttribute('data-pick-atom-1',/.+,.+/);const box=(await scene.boundingBox())!,[x,y]=(await scene.getAttribute('data-pick-atom-1'))!.split(',').map(Number);
 await page.mouse.click(box.x+x,box.y+y);
 await expect(page.locator('.diagram-guide')).toContainText('Oxygen');
 await expect(page.locator('.generated-lab')).toContainText('No dynamical solver');
 await page.getByRole('button',{name:'Reset generated scene',exact:true}).click();
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();
 await expect(page.locator('.diagram-save-notice')).toContainText('saved on this device');
 await page.reload();await expect(page.getByTestId('diagram-render-status')).toHaveText('Retrieved scientific model rendered');
 await page.getByTestId('generated-scene').screenshot({path:'.local/diagram-molecule-rendered.png'});
});
