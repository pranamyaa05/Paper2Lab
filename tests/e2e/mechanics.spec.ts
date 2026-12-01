import {test,expect} from '@playwright/test';
test.beforeEach(async({page})=>page.on('pageerror',error=>{throw error;}));
test('spring controls change exact motion while the canvas and camera remain stable',async({page,request})=>{
 await page.goto('/reference/#/spring_mass');const scene=page.getByTestId('generated-scene');await expect(scene).toHaveAttribute('data-asset-mode','glb');await expect(scene).toHaveAttribute('data-canvas-id',/.+/);const id=await scene.getAttribute('data-canvas-id');
 await page.getByLabel('Mechanics timeline',{exact:true}).fill('1');const old=await page.getByTestId('mechanics-reading').innerText();await page.getByLabel('Spring stiffness',{exact:true}).fill('24');await page.getByLabel('Mechanics timeline',{exact:true}).fill('1');await expect(page.getByTestId('mechanics-reading')).not.toHaveText(old);await expect(scene).toHaveAttribute('data-canvas-id',id!);
 const response=await request.post('/api/mechanics/spring_mass/run',{data:{parameters:{stiffness:24}}});expect(response.ok()).toBeTruthy();expect((await response.json()).verification.checks.every((c:{passed:boolean})=>c.passed)).toBeTruthy();
 await page.getByRole('button',{name:'Run mechanics',exact:true}).click();await expect.poll(async()=>Number(await page.getByTestId('mechanics-workspace').getAttribute('data-time'))).toBeGreaterThan(1);await page.getByRole('button',{name:'Pause mechanics',exact:true}).click();
 await page.getByRole('button',{name:'Save Experiment',exact:true}).click();await expect(page.getByTestId('diagram-render-status')).toHaveText('Retrieved scientific model rendered');await page.reload();await expect(page.getByLabel('Spring stiffness',{exact:true})).toHaveValue('24');await expect(scene).toHaveAttribute('data-asset-mode','glb');await scene.screenshot({path:'docs/screenshots/spring-mass.png'});
});
test('Atwood acceleration, tension, equal-mass equilibrium and travel are calculated',async({page,request})=>{
 await page.goto('/reference/#/atwood_pulley');const scene=page.getByTestId('generated-scene');await expect(scene).toHaveAttribute('data-asset-mode','glb');await page.getByLabel('Mass 2',{exact:true}).fill('2');await expect(page.getByTestId('mechanics-summary')).toContainText('3.2700');
 await page.getByLabel('Mass 1',{exact:true}).fill('2');await expect(page.getByTestId('mechanics-summary')).toContainText('acceleration: 0.0000');await page.getByLabel('Mechanics timeline',{exact:true}).fill('5');await expect(page.getByTestId('mechanics-reading')).toContainText('Displacement: 0.0000');
 const response=await request.post('/api/mechanics/atwood_pulley/run',{data:{parameters:{mass1:1,mass2:2}}});const result=await response.json();expect(result.summary.acceleration).toBeCloseTo(3.27,12);expect(Math.abs(result.series.at(-1).displacement)).toBeLessThanOrEqual(1.000000001);
 await scene.screenshot({path:'docs/screenshots/atwood-pulley.png'});
});
