import { chromium } from '@playwright/test';
const base = process.env.PAPER2LAB_SMOKE_URL || 'http://127.0.0.1:8001';
const browser = await chromium.launch({ headless: true, executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE });
const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
const errors = [];
page.on('pageerror', error => errors.push(error.message));
try {
  for (const id of ['pendulum','indicator','neuron']) {
    await page.goto(`${base}/#/${id}`);
    await page.getByTestId('science-scene').waitFor();
    await page.locator('canvas').waitFor();
    await page.waitForTimeout(600);
    if (id === 'pendulum') {
      await page.getByRole('button',{name:'Start experiment',exact:true}).click();
      await page.waitForTimeout(250);
      await page.getByRole('button',{name:'Pause experiment',exact:true}).click();
    }
    if (id === 'neuron') await page.getByLabel('Experiment timeline').fill('15');
    await page.waitForSelector('[data-testid="scientific-chart"][data-ready="true"]');
    if(id!=='indicator')await page.waitForFunction(()=>{const plot=document.querySelector('[data-testid="scientific-chart"]');const timeline=document.querySelector('[aria-label="Experiment timeline"]');return plot&&timeline&&Math.abs(Number(plot.dataset.cursor)-Number(timeline.value))<.05;});
    await page.screenshot({path:`.local/production-${id}.png`,fullPage:true});
    console.log(`${id}: production scene loaded; canvas=${await page.locator('canvas').count()}`);
  }
  await page.goto(base);
  await page.getByRole('heading',{name:'Science belongs in your hands.'}).waitFor();
  await page.waitForTimeout(500);
  await page.screenshot({path:'.local/production-home.png',fullPage:true});
  await page.goto(`${base}/#/indicator`);
  await page.getByRole('tab',{name:'Lab partner',exact:true}).click();
  await page.getByRole('button',{name:'Explain this observation',exact:true}).click();
  await page.locator('.tutor-response').waitFor();
  if (!(await page.locator('.tutor-response').innerText()).includes('2.00')) throw new Error('Missing calculated tutor observation');
  const response = await page.request.post(`${base}/api/simulations/pendulum/validate`,{data:{parameters:{}}});
  if (!(await response.json()).valid) throw new Error('Runtime invariants failed');
  const neuron=await page.request.post(`${base}/api/simulations/neuron/run`,{data:{parameters:{stimulusPosition:12,stimulusDuration:2.125}}});
  const cable=await neuron.json();
  if(!neuron.ok()||cable.series[0].recoveryState.length!==24||cable.series[0].value!==cable.series[0].state[12])throw new Error('Upgraded spatial model API mismatch');
  await page.setViewportSize({width:390,height:844});
  await page.goto(`${base}/#/pendulum`);
  await page.locator('canvas').waitFor();
  await page.waitForTimeout(300);
  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw new Error('Mobile overflow');
  await page.screenshot({path:'.local/production-mobile.png',fullPage:true});
  if (errors.length) throw new Error(errors.join('\n'));
  console.log('Production smoke passed: all 3 scenes, playback, API invariants, tutor fallback, mobile layout; no page errors.');
} finally { await browser.close(); }
