import { test, expect } from '@playwright/test';
import contract from '../../shared/backend-contract.json' with { type: 'json' };
import { defaults } from '../../src/science/types';

test.beforeEach(async ({ page }) => {
  page.on('pageerror', error => { throw error; });
});

test('actual Vite proxy accepts upgraded parameters and the UI uses backend results', async ({ page, request }) => {
  const health = await request.get('/api/health');
  expect(health.status()).toBe(200);
  expect(await health.json()).toMatchObject({ status: 'ok', ...contract });
  for (const [id, parameters] of [
    ['pendulum', { ...defaults.pendulum, initialVelocity: 0.75 }],
    ['neuron', { ...defaults.neuron, stimulusDuration: 3, stimulusPosition: 8 }],
  ] as const) {
    const response = await request.post(`/api/simulations/${id}/run`, { data: { parameters } });
    expect(response.status()).toBe(200);
    const body = await response.json();
    expect(body.parameters).toEqual(parameters);
    expect(body.engine).toContain('SciPy');
    expect(body.series.length).toBeGreaterThan(500);
    const schema = await request.get(`/api/experiments/${id}`);
    expect((await schema.json()).parameters.properties).toHaveProperty(id === 'pendulum' ? 'initialVelocity' : 'stimulusPosition');
  }
  await page.goto('/reference/#/pendulum');
  await expect(page.locator('.engine-status')).toContainText('FastAPI');
  await expect(page.locator('.engine-status')).toContainText('SciPy');
  const pendulum = page.waitForResponse(r => r.url().endsWith('/api/simulations/pendulum/run') && r.request().postDataJSON().parameters.initialVelocity === 0.75);
  await page.getByLabel('Initial angular velocity', { exact: true }).fill('0.75');
  const pendulumResponse = await pendulum;
  expect(pendulumResponse.status()).toBe(200);
  expect((await pendulumResponse.json()).series[0].secondary).toBeCloseTo(0.75);
  await expect(page.getByLabel('Initial angular velocity', { exact: true })).toBeVisible();
  await page.locator('.lab-tabs').getByRole('link', { name: 'Excitable neuron cable' }).click();
  const neuron = page.waitForResponse(r => r.url().endsWith('/api/simulations/neuron/run') && r.request().postDataJSON().parameters.stimulusDuration === 3);
  await page.getByLabel('Stimulus duration', { exact: true }).fill('3');
  expect((await neuron).status()).toBe(200);
  const located = page.waitForResponse(r => r.url().endsWith('/api/simulations/neuron/run') && r.request().postDataJSON().parameters.stimulusPosition === 8);
  // The user-facing segment number is one-based; the API index is zero-based.
  await page.getByLabel('Stimulus location', { exact: true }).fill('9');
  const locatedResponse = await located;
  expect(locatedResponse.status()).toBe(200);
  expect((await locatedResponse.json()).parameters).toMatchObject({ stimulusDuration: 3, stimulusPosition: 8 });
  await expect(page.locator('.engine-status')).toContainText('SciPy');
});

for (const mismatch of ['missing', 'schema', 'model'] as const) {
  test(`a ${mismatch} version blocks simulation until Offline mode is explicitly chosen`, async ({ page }) => {
    const health = { status: 'ok', integrations: {}, ...(mismatch === 'missing' ? {} : { ...contract, ...(mismatch === 'schema' ? { schemaVersion: 1 } : { modelVersion: 'lab-v1' }) }) };
    let runs = 0;
    await page.route('**/api/health', route => route.fulfill({ json: health }));
    await page.route('**/api/simulations/**/run', route => { runs++; return route.abort(); });
    await page.goto('/reference/#/pendulum');
    await expect(page.getByRole('alert')).toContainText('Backend compatibility error');
    await expect(page.getByRole('button', { name: 'Start experiment', exact: true })).toBeHidden();
    expect(runs).toBe(0);
    await page.getByRole('button', { name: 'Use Offline mode (browser solver)', exact: true }).click();
    await expect(page.getByTestId('backend-status')).toHaveAttribute('data-mode', 'offline');
    await expect(page.locator('.engine-status')).toHaveText('Offline mode · browser solver');
    await page.getByLabel('Initial angular velocity', { exact: true }).fill('0.75');
    await page.getByRole('button', { name: 'Start experiment', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Pause experiment', exact: true })).toBeVisible();
    expect(runs).toBe(0);
  });
}

for (const status of [422, 500, 'network'] as const) {
  test(`simulation ${status} failure is visible and does not silently use the browser solver`, async ({ page }) => {
    await page.route('**/api/health', route => route.fulfill({ json: { status: 'ok', ...contract, integrations: {} } }));
    await page.route('**/api/simulations/**/run', route => status === 'network' ? route.abort() : route.fulfill({ status, json: { detail: 'Deliberate test failure' } }));
    await page.goto('/reference/#/pendulum');
    await expect(page.getByTestId('backend-status')).toHaveAttribute('data-mode', 'error');
    if (status !== 'network') await expect(page.getByRole('alert')).toContainText(`HTTP ${status}`);
    await expect(page.getByRole('button', { name: 'Start experiment', exact: true })).toBeHidden();
    await expect(page.getByRole('button', { name: 'Save this run', exact: true })).toBeHidden();
    await page.getByRole('button', { name: 'Use Offline mode (browser solver)', exact: true }).click();
    await expect(page.getByRole('button', { name: 'Start experiment', exact: true })).toBeVisible();
    await expect(page.getByTestId('backend-status')).toContainText('Offline mode');
    await page.unroute('**/api/simulations/**/run');
    await page.getByRole('button', { name: 'Use FastAPI', exact: true }).click();
    await expect(page.locator('.engine-status')).toContainText('SciPy');
    await expect(page.getByRole('button', { name: 'Start experiment', exact: true })).toBeVisible();
  });
}

test('retry recovers after an incompatible backend is replaced', async ({ page }) => {
  await page.route('**/api/health', route => route.fulfill({ json: { status: 'ok', integrations: {} } }));
  await page.goto('/reference/#/neuron');
  await expect(page.getByRole('alert')).toContainText('Backend compatibility error');
  await page.unroute('**/api/health');
  await page.getByRole('button', { name: 'Retry backend connection', exact: true }).click();
  await expect(page.locator('.engine-status')).toContainText('SciPy');
  await expect(page.getByLabel('Stimulus duration', { exact: true })).toBeVisible();
});
