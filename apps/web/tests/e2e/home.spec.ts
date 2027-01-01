import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';


async function seriousViolations(page: Page) {
  // A theme change starts colour transitions; measure contrast once they have finished.
  await page.evaluate(async () => { await Promise.all(document.getAnimations().map((a) => a.finished.catch(() => {}))); });
  const report = await new AxeBuilder({ page }).analyze();
  return report.violations.filter((v) => ['serious', 'critical'].includes(v.impact ?? ''));
}

test.describe('home page', () => {
  test.beforeEach(async ({ page }) => {
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toContainText('Passport photos, sized exactly.');
  });

  test('the hero links to the studio and holds no picker or photo intake', async ({ page }) => {
    await expect(page.getByRole('link', { name: 'Open the photo studio', exact: true })).toHaveAttribute('href', '/studio/');
    await expect(page.getByRole('combobox')).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Take photo', exact: true })).toHaveCount(0);
    await expect(page.getByRole('button', { name: 'Try a sample', exact: true })).toHaveCount(0);
  });

  test('sections and links to the size pages are present', async ({ page }) => {
    await expect(page.getByRole('heading', { name: 'How it works' })).toBeVisible();
    await expect(page.getByRole('link', { name: '35 × 45 mm', exact: true }).first()).toHaveAttribute('href', '/35x45-photo/');
    await expect(page.getByRole('link', { name: '2 × 2 in (50.8 × 50.8 mm)', exact: true }).first()).toHaveAttribute('href', '/2x2-photo/');
    await expect(page.getByRole('img', { name: /4 by 6 inch print sheet/ })).toBeVisible();
    await expect(page.getByText('Synthetic demo portrait')).toBeVisible();
    const text = await page.locator('.hm').innerText();
    expect(text).not.toMatch(/\b(compliant|approved|guaranteed|verified|official|donat)/i);
  });
});

test('home has no serious accessibility violations in light, dark or mobile, and never scrolls sideways', async ({ page }) => {
  await page.goto('/');
  expect(await seriousViolations(page)).toEqual([]);

  await page.emulateMedia({ colorScheme: 'dark' });
  expect(await seriousViolations(page)).toEqual([]);
  await page.emulateMedia({ colorScheme: 'light' });

  await page.setViewportSize({ width: 375, height: 812 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await seriousViolations(page)).toEqual([]);
  await page.emulateMedia({ colorScheme: 'dark' });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  expect(await seriousViolations(page)).toEqual([]);
});
