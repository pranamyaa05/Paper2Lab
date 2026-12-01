import { test, expect } from '@playwright/test';

test('trace indicator changes color visibility without changing pH; bottle, undo and notebook preserve its state', async ({ page }) => {
  page.on('pageerror', error => { throw error; });
  await page.goto('/reference/#/indicator');
  await expect(page.getByTestId('indicator-status')).toContainText('preloaded by default');
  await page.getByRole('button', { name: 'Prepare near endpoint · add 24 mL base' }).click();
  await page.getByRole('button', { name: 'Add 1 mL NaOH', exact: true }).click();
  await page.getByRole('button', { name: '0.05 mL', exact: true }).click();
  await page.getByRole('button', { name: 'Add 0.05 mL NaOH', exact: true }).click();
  await expect(page.getByTestId('ph-reading')).toHaveText('9.00');
  const volume = page.locator('.reading').filter({ hasText: 'Solution volume' }).locator('strong');
  const initialVolume = await volume.innerText();
  await page.getByRole('button', { name: 'View without indicator', exact: true }).click();
  const scene = page.getByTestId('science-scene').first();
  await expect(scene).toHaveAttribute('data-indicator-present', 'false');
  await expect(scene).toHaveAttribute('data-solution-color', 'afcedc');
  await expect(page.locator('.model-observation')).toContainText('Absent (colorless)');
  await expect(page.getByTestId('ph-reading')).toHaveText('9.00');
  await expect(volume).toHaveText(initialVolume);
  await scene.screenshot({ path: '.local/phenolphthalein-absent.png' });
  await page.getByRole('button', { name: 'Save this run', exact: true }).click();

  // Raycast the amber indicator bottle, rather than invoking a state setter.
  await scene.scrollIntoViewIfNeeded();
  await expect(scene).toHaveAttribute('data-indicator-bottle', /\d/);
  const rect = (await scene.boundingBox())!;
  const [x, y] = (await scene.getAttribute('data-indicator-bottle'))!.split(',').map(Number);
  await page.mouse.click(rect.x + x, rect.y + y);
  await expect(scene).toHaveAttribute('data-indicator-present', 'true');
  await expect(scene).not.toHaveAttribute('data-solution-color', 'afcedc');
  await expect(page.locator('.model-observation')).toContainText('Pale pink');
  await expect(page.getByTestId('ph-reading')).toHaveText('9.00');
  await expect(volume).toHaveText(initialVolume);
  await scene.screenshot({ path: '.local/phenolphthalein-present.png' });

  await page.getByRole('button', { name: 'Undo last action', exact: true }).click();
  await expect(scene).toHaveAttribute('data-indicator-present', 'false');
  await page.getByRole('button', { name: 'Add two trace drops', exact: true }).click();
  await expect(scene).toHaveAttribute('data-indicator-present', 'true');
  await page.getByLabel('Compare with saved run').selectOption({ index: 1 });
  await page.getByRole('button', { name: 'Compare side by side', exact: true }).click();
  await expect(page.getByTestId('science-scene').nth(1)).toHaveAttribute('data-indicator-present', 'false');

  await page.reload();
  await page.getByRole('tab', { name: /Notebook/ }).click();
  await page.getByRole('button', { name: 'Restore saved state', exact: true }).click();
  await expect(page.getByTestId('science-scene').first()).toHaveAttribute('data-indicator-present', 'false');
  await expect(page.getByTestId('ph-reading')).toHaveText('9.00');
  await page.getByRole('tab', { name: 'Lab partner', exact: true }).click();
  await page.getByRole('button', { name: 'Explain this observation', exact: true }).click();
  await expect(page.locator('.tutor-response')).toContainText('Phenolphthalein is absent');
  await page.getByRole('button', { name: 'Reset experiment', exact: true }).click();
  await expect(page.getByTestId('indicator-status')).toContainText('Present');
  await expect(page.getByTestId('ph-reading')).toHaveText('2.00');
});
