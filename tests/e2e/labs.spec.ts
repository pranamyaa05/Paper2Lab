import { test, expect } from '@playwright/test';

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => { throw error; });
});

test('pendulum: manipulate, run, pause, save, compare, and export', async ({ page }) => {
  await page.goto('/reference/#/pendulum');
  await expect(page.getByRole('heading', {name:'The rhythm of gravity.'})).toBeVisible();
  await page.getByRole('button', {name:'Moon', exact:true}).click();
  await expect(page.getByLabel('Gravity', {exact:true})).toHaveValue('1.62');
  await page.getByRole('button', {name:'Start experiment', exact:true}).click();
  await expect(page.getByRole('button', {name:'Pause experiment',exact:true})).toBeVisible();
  await page.waitForTimeout(400);
  expect(Number(await page.getByLabel('Experiment timeline').inputValue())).toBeGreaterThan(0);
  await page.getByRole('button', {name:'Pause experiment',exact:true}).click();
  await page.getByRole('button', {name:'Save this run',exact:true}).click();
  await expect(page.locator('.toast')).toContainText('Run saved');
  await page.getByRole('button', {name:'Earth',exact:true}).click();
  await page.getByLabel('Compare with saved run').selectOption({index:1});
  await expect(page.locator('.chart-legend')).toContainText('Saved run');
  await page.getByRole('button', {name:'Energy',exact:true}).click();
  await expect(page.getByRole('heading', {name:'Where does the energy go?'})).toBeVisible();
  const download = page.waitForEvent('download');
  await page.getByRole('button', {name:'Export calculated data'}).click();
  expect((await download).suggestedFilename()).toBe('paper2lab-pendulum.csv');
  await page.screenshot({path:'.local/qa-pendulum.png',fullPage:true});
});

test('chemistry: equivalence, pink transition, reversibility, and synchronized replay', async ({ page }) => {
  await page.goto('/reference/#/indicator');
  await expect(page.getByTestId('ph-reading')).toHaveText('2.00');
  await page.getByRole('button', {name:'Prepare near endpoint · add 24 mL base'}).click();
  await expect(page.getByTestId('ph-reading')).toHaveText('3.69');
  await page.getByRole('button', {name:'1 mL',exact:true}).click();
  await page.getByRole('button', {name:'Add 1 mL NaOH',exact:true}).click();
  await expect(page.getByTestId('ph-reading')).toHaveText('7.00');
  await page.getByRole('button', {name:'0.05 mL',exact:true}).click();
  await page.getByRole('button', {name:'Add 0.05 mL NaOH',exact:true}).click();
  await expect(page.getByTestId('ph-reading')).toHaveText('9.00');
  await expect(page.locator('.model-observation')).toContainText('Pale pink');
  await page.getByRole('button', {name:'HCl · acid',exact:true}).click();
  await page.getByRole('button', {name:'0.1 mL',exact:true}).click();
  await page.getByRole('button', {name:'Add 0.1 mL HCl',exact:true}).click();
  await expect(page.getByTestId('ph-reading')).toHaveText('5.00');
  await page.getByLabel('Experiment timeline').fill('0');
  await expect(page.getByTestId('ph-reading')).toHaveText('2.00');
  await page.getByLabel('Experiment timeline').fill('3');
  await expect(page.getByTestId('ph-reading')).toHaveText('9.00');
  await page.getByRole('button', {name:'Save this run',exact:true}).click();
  await page.screenshot({path:'.local/qa-indicator.png',fullPage:true});
});

test('neuron: threshold, propagation and recovery', async ({ page }) => {
  await page.goto('/reference/#/neuron');
  await page.getByRole('button', {name:'Below threshold',exact:true}).click();
  await expect(page.locator('.model-observation')).toContainText('No signal reached');
  await page.getByRole('button', {name:'Single impulse',exact:true}).click();
  await expect(page.locator('.model-observation')).toContainText('A travelling excitation emerged');
  await page.getByRole('button', {name:'Recovery test',exact:true}).click();
  await expect(page.getByRole('switch', {name:'Send a second pulse'})).toHaveAttribute('aria-checked','true');
  await expect(page.locator('.reading').filter({hasText:'Spikes in full run'}).locator('strong')).toHaveText('1');
  await page.getByLabel('Pulse spacing', {exact:true}).fill('40');
  await expect(page.locator('.reading').filter({hasText:'Spikes in full run'}).locator('strong')).toHaveText('2');
  await page.getByRole('button', {name:'Apply stimulation',exact:true}).click();
  await expect(page.getByRole('button', {name:'Pause experiment',exact:true})).toBeVisible();
  await page.getByLabel('Experiment timeline').fill('20');
  await page.screenshot({path:'.local/qa-neuron.png',fullPage:true});
});

test('prediction, transparent tutor fallback, and unsupported upload', async ({page}) => {
  await page.goto('/reference/#/pendulum');
  await page.getByRole('button', {name:'It stays the same',exact:true}).click();
  await page.getByRole('button', {name:'Check my prediction',exact:true}).click();
  await expect(page.locator('.prediction-answer')).toContainText('You’ve got it');
  await page.getByRole('tab', {name:'Lab partner',exact:true}).click();
  await page.getByRole('button', {name:'Explain this observation',exact:true}).click();
  await expect(page.locator('.tutor-response')).toContainText('2.46');
  await page.getByRole('button', {name:'Upload a diagram',exact:true}).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.locator('input[type=file]').setInputFiles({name:'wrong.txt',mimeType:'text/plain',buffer:Buffer.from('not an image')});
  await expect(page.getByRole('alert')).toContainText('PNG or JPEG');
  await page.getByRole('button', {name:'Close upload'}).click();
});

test('mobile navigation and layout remain usable', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto('/reference/');
  await expect(page.getByRole('heading', {name:'Science belongs in your hands.'})).toBeVisible();
  await page.screenshot({path:'.local/qa-home-mobile.png',fullPage:true});
  await page.getByRole('button', {name:'Toggle navigation'}).click();
  await page.getByRole('link', {name:'Experiment library',exact:true}).click();
  await page.getByRole('button', {name:'Open Phenolphthalein titration'}).click();
  await expect(page.getByTestId('ph-reading')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await page.screenshot({path:'.local/qa-lab-mobile.png',fullPage:true});
});

test('switching directly between labs preserves a usable 3D canvas', async ({page}) => {
  await page.goto('/reference/#/pendulum');
  await page.locator('canvas').waitFor();
  await page.locator('.lab-tabs').getByRole('link',{name:'Phenolphthalein titration'}).click();
  await expect(page.getByTestId('ph-reading')).toHaveText('2.00');
  await page.locator('canvas').waitFor();
  await page.locator('.lab-tabs').getByRole('link',{name:'Excitable neuron cable'}).click();
  await expect(page.getByRole('heading',{name:'An idea in motion.'})).toBeVisible();
  await page.locator('canvas').waitFor();
  await page.locator('.lab-tabs').getByRole('link',{name:'Nonlinear pendulum'}).click();
  await page.getByRole('button',{name:'Start experiment',exact:true}).click();
  await expect(page.getByRole('button',{name:'Pause experiment',exact:true})).toBeVisible();
});
