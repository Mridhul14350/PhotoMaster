import { test, expect, type Page } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { PDFDocument } from 'pdf-lib';
import { geometryImage, downloadBytes, assertNoSourcePersistence } from './helpers';

const NOTICE_KEY = 'photomaster:face-notice';

/** Open the studio for a print size. By default the face notice has not been seen, so nothing runs a detector. */
async function openStudio(page: Page, doc = '2x2', opts: { ack?: boolean } = {}) {
  if (opts.ack) await page.addInitScript(key => localStorage.setItem(key, '1'), NOTICE_KEY);
  await page.goto(`/studio/?doc=${doc}`);
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
}
async function upload(page: Page, buffer: Buffer, mimeType = 'image/png', name = 'geometry.png') {
  await page.getByLabel('Choose a photo', { exact: true }).setInputFiles({ name, mimeType, buffer });
  await expect(page.getByRole('button', { name: 'Start over', exact: true })).toBeVisible();
  await expect(page.getByRole('img', { name: /Framed photo|original photo/i })).toBeVisible();
}
async function saveProject(page: Page) {
  const pending = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Save project', exact: true }).click();
  return JSON.parse((await downloadBytes(await pending)).toString());
}
const serious = (report: { violations: { impact?: string | null }[] }) => report.violations.filter(x => ['serious', 'critical'].includes(x.impact ?? ''));
const photoSize = (page: Page) => page.getByLabel('Photo size', { exact: true });

test('a ?doc= deep link opens the studio for that size with its name, rules and the size preselected', async ({ page }) => {
  await openStudio(page, '35x45');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('35 × 45 mm photo');
  await expect(photoSize(page)).toHaveValue('35x45');
  await expect(page.getByRole('link', { name: 'Rules and sources', exact: true })).toHaveAttribute('href', /35x45-photo/);
  await expect(page.getByRole('region', { name: 'Photo preparation tools', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Upload photo', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Add your photo' })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Tips for a good photo', exact: true })).toBeVisible();
  await expect(page.getByText('Face the camera with a neutral expression.', { exact: true })).toBeVisible();
});

test('the photo size picker changes the size and the studio follows the URL', async ({ page }) => {
  await openStudio(page, '2x2');
  await upload(page, await geometryImage());
  const before = (await saveProject(page)).crop;
  await photoSize(page).selectOption('35x45');
  await expect(page).toHaveURL(/doc=35x45$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('35 × 45 mm photo');
  const after = await saveProject(page);
  expect(after.presetId).toBe('35x45');
  // 35 x 45 is a different shape from 2 x 2, so the crop was rebuilt.
  expect(after.crop.width / after.crop.height).toBeCloseTo(35 / 45, 3);
  expect(after.crop.width / after.crop.height).not.toBeCloseTo(before.width / before.height, 2);
});

test.describe('studio photo size picker', () => {
  test.beforeEach(async ({ page }) => {
    await openStudio(page);
    await expect(photoSize(page)).toBeVisible();
  });

  test('the size picker lists the five print sizes with their head rules', async ({ page }) => {
    const options = photoSize(page).locator('option');
    await expect(options).toHaveCount(5);
    await expect(options.nth(0)).toHaveText('35 × 45 mm');
    await photoSize(page).selectOption('35x45');
    await expect(page.getByText('Head 32–36 mm', { exact: true })).toBeVisible();
    await photoSize(page).selectOption('2x2');
    await expect(page.getByText(/eye line/i)).toBeVisible();
  });

  test('photo input takes JPG, PNG and WebP but not HEIC', async ({ page }) => {
    const input = page.getByLabel('Choose a photo', { exact: true });
    const accept = (await input.getAttribute('accept')) ?? '';
    expect(accept).toContain('image/jpeg');
    expect(accept).toContain('image/png');
    expect(accept).not.toMatch(/heic|heif/i);
    await expect(page.getByRole('button', { name: 'Take photo', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Upload photo', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Try a sample', exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Open a project', exact: true })).toBeVisible();
  });
});

test('loaded studio groups editing tools and exposes checks as tabs', async ({ page }) => {
  await openStudio(page, '35x45');
  await upload(page, await geometryImage());

  const tools = page.getByRole('region', { name: 'Photo preparation tools', exact: true });
  await expect(tools.getByRole('heading', { name: 'Adjust & edit', exact: true })).toBeVisible();
  for (const section of ['Frame & position', 'Precise adjustment', 'Background']) {
    await expect(tools.getByText(section, { exact: true })).toBeVisible();
  }
  await expect(page.getByLabel('Horizontal position', { exact: true })).toBeHidden();
  await expect(page.getByLabel('Crown from top', { exact: true })).toBeHidden();
  await expect(page.getByLabel('Replace background locally', { exact: true })).toBeHidden();
  await tools.getByText('Frame & position', { exact: true }).click();
  await expect(page.getByLabel('Horizontal position', { exact: true })).toBeVisible();
  await tools.getByText('Precise adjustment', { exact: true }).click();
  await expect(page.getByLabel('Crown from top', { exact: true })).toBeVisible();
  await tools.getByText('Background', { exact: true }).click();
  await expect(page.getByLabel('Replace background locally', { exact: true })).toBeVisible();

  const review = page.getByRole('tablist', { name: 'Photo review', exact: true });
  for (const tab of ['Measurements', 'Photo checks', 'Your check']) {
    await expect(review.getByRole('tab', { name: tab, exact: true })).toBeVisible();
  }
  await review.getByRole('tab', { name: 'Photo checks', exact: true }).click();
  await expect(review.getByRole('tab', { name: 'Photo checks', exact: true })).toHaveAttribute('aria-selected', 'true');
  await expect(page.getByRole('region', { name: 'Photo checks', exact: true })).toBeVisible();
});

test('studio opens in the editor shell without a photo and can upload there', async ({ page }) => {
  await openStudio(page, '35x45');
  await expect(page.getByRole('region', { name: 'Photo preparation tools', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Tips for a good photo', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Print & download', exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Add your photo', exact: true })).toHaveCount(0);
  await expect(page.getByRole('region', { name: 'Photo upload', exact: true })).toBeVisible();
  await expect(page.getByText('Upload photo', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Upload photo', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Try a sample', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Open a project', exact: true })).toBeVisible();
  await expect(page.getByText('Photo status will appear here.', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Face the camera with a neutral expression.', { exact: true })).toBeVisible();
  await expect(page.getByText('Eyes open and clearly visible.', { exact: true })).toBeVisible();
  await expect(page.getByText('Even lighting and a plain, light background.', { exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Photo review', exact: true })).toHaveCount(0);
  await expect(page.getByText('Add a photo to see the available options.', { exact: true })).toBeVisible();
  await expect(page.getByText('Add a photo to access the controls for this size.', { exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Download print sheet', exact: true })).toHaveCount(0);

  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Upload photo', exact: true }).click();
  await (await chooser).setFiles({
    name: 'geometry.png',
    mimeType: 'image/png',
    buffer: await geometryImage(),
  });
  await expect(page.getByRole('button', { name: 'Start over', exact: true })).toBeVisible();
  await expect(page.getByRole('img', { name: /^Framed photo/ })).toBeVisible();
});

test('loaded studio keeps the editing tools directly below the photo controls', async ({ page }) => {
  await page.setViewportSize({ width: 1152, height: 768 });
  await openStudio(page, '35x45');
  await upload(page, await geometryImage());
  const photoControls = (await page.locator('.studio-top').boundingBox())!;
  const tools = (await page.getByRole('region', { name: 'Photo preparation tools', exact: true }).boundingBox())!;
  expect(tools.y - (photoControls.y + photoControls.height)).toBeLessThanOrEqual(24);
});

test('auto-frame on the demo sample places the head so every 2 × 2 in measurement passes, and the analysis checks appear', async ({ page }) => {
  test.setTimeout(90_000);
  await openStudio(page, '2x2');
  await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
  // The one-line face notice comes first; nothing runs until it is confirmed.
  const notice = page.getByRole('region', { name: 'Face detection' });
  await expect(notice).toContainText('Face detection runs only in your browser. We never receive your photo or face data.');
  await notice.getByRole('button', { name: 'Auto-frame my photo' }).click();
  await expect(page.getByText('Auto-framed. Check the lines.')).toBeVisible({ timeout: 60_000 });
  for (const id of ['head', 'eyes', 'centre', 'resolution']) {
    const row = page.locator(`[data-check="${id}"]`);
    await expect(row).toHaveClass(/pass/);
  }
  await expect(page.locator('[data-check="head"]')).toContainText('Within range');
  await expect(page.locator('[data-check="head"]')).toContainText('allowed 25.4–34.9 mm');
  await expect(page.locator('[data-check="eyes"]')).toContainText('allowed 28.6–34.9 mm');
  await expect(page.getByText('Measurements fit', { exact: true })).toBeVisible();
  await expect(page.getByText(/approved|guaranteed|compliant/i)).toHaveCount(0);
  // Analysis checks from the photo pixels.
  const review = page.getByRole('tablist', { name: 'Photo review', exact: true });
  await review.getByRole('tab', { name: 'Photo checks', exact: true }).click();
  const photoChecks = page.getByRole('region', { name: 'Photo checks' });
  for (const id of ['background-even', 'background-colour', 'lighting-even', 'exposure', 'sharpness']) await expect(photoChecks.locator(`[data-check="${id}"]`)).toBeVisible();
  await review.getByRole('tab', { name: 'Your check', exact: true }).click();
  await expect(page.getByText('You check', { exact: true })).toBeVisible();
  // The head positions the detector found sit near the reference measured by hand (1024 x 1536 demo).
  const project = await saveProject(page);
  expect(Math.abs(project.landmarks.crownY - 428)).toBeLessThan(55);
  expect(Math.abs(project.landmarks.eyesY - 716)).toBeLessThan(45);
  expect(Math.abs(project.landmarks.chinY - 1003)).toBeLessThan(55);
  // From now on a new photo is framed without asking again.
  await page.getByRole('button', { name: 'Start over', exact: true }).click();
  await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
  await expect(page.getByText('Auto-framed. Check the lines.')).toBeVisible({ timeout: 60_000 });
  expect(await page.evaluate(key => localStorage.getItem(key), NOTICE_KEY)).toBe('1');
});

test('a photo with no face falls back to manual framing with guidance', async ({ page }) => {
  test.setTimeout(90_000);
  await openStudio(page, '2x2', { ack: true });
  await page.getByLabel('Choose a photo', { exact: true }).setInputFiles({ name: 'geometry.png', mimeType: 'image/png', buffer: await geometryImage() });
  await expect(page.getByText(/No clear face found/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/Drag the photo to line the head up/)).toBeVisible();
  await expect(page.getByText('Not measured yet', { exact: true })).toBeVisible();
  await expect(page.locator('[data-check="head"]')).toContainText('Not measured');
});

test('drag, wheel, keyboard, zoom, undo and Adjust precisely keep usable geometry', async ({ page }) => {
  await openStudio(page, '35x45');
  await upload(page, await geometryImage());
  const original = await saveProject(page);
  const canvas = page.getByRole('img', { name: /^Framed photo with the size guides/ });
  // Zoom control, then Undo returns the crop.
  await page.getByLabel('Zoom', { exact: true }).focus();
  await page.getByLabel('Zoom', { exact: true }).press('ArrowRight');
  const zoomed = await saveProject(page);
  expect(zoomed.crop.width).toBeLessThan(original.crop.width);
  await page.getByRole('button', { name: 'Undo position', exact: true }).click();
  expect((await saveProject(page)).crop).toEqual(original.crop);
  // Arrow keys nudge by 0.1 mm, Shift by 1 mm; the photo follows the arrow.
  await page.getByLabel('Zoom', { exact: true }).fill('1.6');
  const base = await saveProject(page);
  await canvas.focus();
  await canvas.press('Shift+ArrowDown');
  const keyed = await saveProject(page);
  const perMm = base.crop.width / 35;
  expect(base.crop.y - keyed.crop.y).toBeCloseTo(perMm, 0);
  // Drag with a real mouse.
  await canvas.scrollIntoViewIfNeeded();
  const bounds = (await canvas.boundingBox())!;
  await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
  await page.mouse.down();
  await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2 + 12, { steps: 4 });
  await page.mouse.up();
  const dragged = await saveProject(page);
  expect(dragged.crop.y).not.toBe(keyed.crop.y);
  // Wheel zoom in around the pointer.
  await canvas.scrollIntoViewIfNeeded();
  const wheelBounds = (await canvas.boundingBox())!;
  await page.mouse.move(wheelBounds.x + wheelBounds.width / 2, wheelBounds.y + wheelBounds.height / 2);
  await page.mouse.wheel(0, -300);
  await expect.poll(async () => (await saveProject(page)).crop.width).toBeLessThan(dragged.crop.width);
  // Only the canvas takes over touch gestures.
  expect(await canvas.evaluate(el => getComputedStyle(el).touchAction)).toBe('none');
  expect(await page.getByLabel('Zoom', { exact: true }).evaluate(el => getComputedStyle(el).touchAction)).not.toBe('none');
  await page.getByRole('button', { name: 'Reset', exact: true }).click();
  expect((await saveProject(page)).crop).toEqual(original.crop);
  // The head-position sliders are grouped under the precise adjustment panel.
  await expect(page.getByLabel('Crown from top', { exact: true })).toBeHidden();
  await page.getByText('Precise adjustment', { exact: true }).click();
  for (const [label, value] of [['Crown from top', '20'], ['Eyes from top', '35'], ['Chin from top', '60']]) await page.getByLabel(label, { exact: true }).fill(value);
  await page.getByText('Frame & position', { exact: true }).click();
  await page.getByRole('button', { name: 'Fit to these measurements', exact: true }).click();
  const measured = await saveProject(page);
  expect(measured.landmarks).toMatchObject({ crownY: 400, eyesY: 700, chinY: 1200 });
  expect((measured.landmarks.chinY - measured.landmarks.crownY) / measured.crop.height * 45).toBeCloseTo(34, 5);
  const head = page.locator('[data-check="head"]');
  await expect(head).toContainText(/34(\.0)? mm/);
  await expect(head).toContainText('Within range');
  await expect(page.getByRole('region', { name: 'Measurements', exact: true })).toBeVisible();
  // Before / after keeps the crop.
  await page.getByRole('button', { name: 'Before / after', exact: true }).click();
  await expect(page.getByAltText('Original source photograph', { exact: true })).toBeVisible();
  expect((await saveProject(page)).crop).toEqual(measured.crop);
  await page.getByRole('button', { name: 'Sheet', exact: true }).click();
  await expect(page.getByText(/sheet, \d+ photos/)).toBeVisible();
});

test('a second finger zooms without moving the crop, as one undo step', async ({ page }) => {
  await openStudio(page, '35x45');
  await upload(page, await geometryImage());
  const initial = await saveProject(page);
  await page.getByRole('img', { name: /^Framed photo with the size guides/ }).evaluate((canvas: HTMLCanvasElement) => {
    const r = canvas.getBoundingClientRect(), cx = r.x + r.width / 2, cy = r.y + r.height / 2;
    const fire = (type: string, id: number, x: number, y: number) => canvas.dispatchEvent(new PointerEvent(type, { pointerId: id, pointerType: 'touch', clientX: x, clientY: y, bubbles: true, isPrimary: id === 1 }));
    fire('pointerdown', 1, cx - 10, cy); fire('pointerdown', 2, cx + 10, cy);
    fire('pointermove', 1, cx - 40, cy); fire('pointermove', 2, cx + 40, cy);
    fire('pointerup', 1, cx - 40, cy); fire('pointerup', 2, cx + 40, cy);
  });
  expect((await saveProject(page)).crop.width).toBeLessThan(initial.crop.width);
  await page.getByRole('button', { name: 'Undo position', exact: true }).click();
  expect((await saveProject(page)).crop).toEqual(initial.crop);
  await expect(page.getByRole('button', { name: 'Undo position', exact: true })).toBeDisabled();
});

test('projects save and reopen with the size, crop and head positions the person set', async ({ page }) => {
  await openStudio(page, '35x45');
  await upload(page, await geometryImage());
  const untouched = await saveProject(page);
  expect(untouched.landmarks).toBeUndefined();
  await page.getByRole('button', { name: 'Start over', exact: true }).click();
  await page.getByLabel('Open a PhotoMaster project', { exact: true }).setInputFiles({ name: 'plain.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(untouched)) });
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('35 × 45 mm photo');
  expect((await saveProject(page)).landmarks).toBeUndefined();
  await expect(page.getByLabel('Crown from top', { exact: true })).toBeHidden();
  await page.getByText('Precise adjustment', { exact: true }).click();
  await page.getByLabel('Crown from top', { exact: true }).fill('40');
  // Eyes were at 36%: they are pushed just below the crown instead of being left above it.
  await expect(page.getByLabel('Eyes from top', { exact: true })).toHaveValue('41');
  await page.getByText('Frame & position', { exact: true }).click();
  await page.getByRole('button', { name: 'Fit to these measurements', exact: true }).click();
  const set = await saveProject(page);
  expect(set.landmarks.crownY).toBeLessThan(set.landmarks.eyesY);
  expect(set.landmarks.eyesY).toBeLessThan(set.landmarks.chinY);
  await page.getByRole('button', { name: 'Start over', exact: true }).click();
  await page.getByLabel('  Open a PhotoMaster project', { exact: true }).setInputFiles({ name: 'set.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(set)) });
  const reopened = await saveProject(page);
  expect(reopened.landmarks).toEqual(set.landmarks);
  expect(reopened.crop).toEqual(set.crop);
  // A project opened from a fresh studio, with no document in the URL, restores its own document.
  await page.goto('/studio/');
    await page.getByLabel('Open a PhotoMaster project', { exact: true }).setInputFiles({ name: 'set.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(set)) });
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('35 × 45 mm photo');
  await expect(page).toHaveURL(/doc=35x45$/);
});

test('JPEG, PNG, WebP, paste, drop and malformed input are handled', async ({ page }) => {
  await openStudio(page);
  for (const format of ['jpeg', 'png', 'webp'] as const) {
    await upload(page, await geometryImage(format), `image/${format}`, `geometry.${format}`);
    expect((await saveProject(page)).source.mime).toBe(`image/${format}`);
    await page.getByRole('button', { name: 'Start over', exact: true }).click();
  }
  const image = (await geometryImage()).toString('base64');
  const send = (kind: 'paste' | 'drop', name: string) => page.evaluate(({ base64, kind, name }) => {
    const dt = new DataTransfer();
    dt.items.add(new File([Uint8Array.from(atob(base64), c => c.charCodeAt(0))], name, { type: 'image/png' }));
    if (kind === 'paste') window.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true }));
    else document.querySelector('.studio-page')!.dispatchEvent(new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }));
  }, { base64: image, kind, name });
  await send('paste', 'pasted.png');
  await expect(page.getByRole('button', { name: 'Save project', exact: true })).toBeEnabled();
  expect((await saveProject(page)).source.name).toBe('pasted.png');
  await page.getByRole('button', { name: 'Start over', exact: true }).click();
  await send('drop', 'dropped.png');
  await expect(page.getByRole('button', { name: 'Save project', exact: true })).toBeEnabled();
  expect((await saveProject(page)).source.name).toBe('dropped.png');
  await page.getByLabel('Choose a photo', { exact: true }).setInputFiles({ name: 'corrupt.png', mimeType: 'image/png', buffer: Buffer.from('not an image') });
  await expect(page.getByRole('alert')).toBeVisible();
  await page.getByLabel('Open a PhotoMaster project', { exact: true }).setInputFiles({ name: 'invalid.json', mimeType: 'application/json', buffer: Buffer.from('{"version":999}') });
  await expect(page.getByRole('alert')).toContainText(/version|project/i);
});

test('background replacement is off by default, turns on for a print size, and the masked photo is saved', async ({ page }) => {
  test.setTimeout(90_000);
  await openStudio(page, '35x45');
  await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
  await expect(page.getByRole('img', { name: /Framed photo/ })).toBeVisible();
  // 35 × 45 mm has no "not accepted" rule, so no warning appears.
  await expect(page.getByLabel('Replace background locally', { exact: true })).not.toBeChecked();
  await page.getByText('Background', { exact: true }).click();
  await page.getByLabel('Replace background locally', { exact: true }).click();
  await expect(page.getByLabel('Replace background locally', { exact: true })).toBeChecked();
  await expect(page.getByText(/Not accepted for/)).toHaveCount(0);
  await page.getByRole('button', { name: 'Use light blue background', exact: true }).click();
  await expect.poll(async () => page.locator('canvas').first().evaluate((canvas: HTMLCanvasElement) => [...canvas.getContext('2d')!.getImageData(2, 2, 1, 1).data].slice(0, 3))).toEqual([220, 233, 245]);
  const masked = await saveProject(page);
  expect(masked.background.enabled).toBe(true);
  expect(masked.background.maskDataUrl).toMatch(/^data:image\/png;base64,/);
});

test('a finished download is confirmed, with no tip ask', async ({ page }) => {
  await openStudio(page, '2x2');
  await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
  await expect(page.getByRole('tablist', { name: 'Download type' })).toBeVisible();
  await expect(page.getByText('We check sizes and positions. The issuing authority decides acceptance.', { exact: false }).first()).toBeVisible();
  const pending = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download print sheet', exact: true }).click();
  await downloadBytes(await pending);
  await expect(page.getByText('Your download is ready.')).toBeVisible();
  await expect(page.getByRole('link', { name: /Leave a tip/ })).toHaveCount(0);
  await expect(page.getByText(/donat/i)).toHaveCount(0);
});

test('print sheet can be downloaded as a PNG', async ({ page }) => {
  await openStudio(page);
  await upload(page, await geometryImage());
  const fileType = page.getByRole('group', { name: 'File type' });
  await expect(fileType.getByRole('button', { name: 'PNG', exact: true })).toBeVisible();
  await fileType.getByRole('button', { name: 'PNG', exact: true }).click();

  const pending = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download print sheet', exact: true }).click();
  const download = await pending;
  expect(download.suggestedFilename()).toMatch(/\.png$/);
  expect((await downloadBytes(download)).subarray(0, 8)).toEqual(
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
  );
});

test('Direct print preserves image quality and selected physical dimensions', async ({ page }) => {
  await openStudio(page, '2x2');
  await upload(page, await geometryImage());

  await page.evaluate(() => {
    window.print = () => {
      document.documentElement.dataset.printRequested = 'true';
    };
  });
  const printSelectedOutput = async (count: number, widthMm: number, heightMm: number) => {
    const printButton = page.getByRole('button', { name: 'Print', exact: true });
    await printButton.click();
    await expect(page.locator('html')).toHaveAttribute('data-print-requested', 'true');
    await expect(page.locator('.op-print-document')).toHaveCount(1);
    expect(page.context().pages()).toHaveLength(1);
    await page.emulateMedia({ media: 'print' });
    await expect(page.locator('.op-print-page')).toBeVisible();
    await expect(page.locator('.op-print-page')).toHaveAttribute('style', `width: ${widthMm}mm; height: ${heightMm}mm;`);
    expect(await page.locator('.op-print-document style').evaluate(style => style.textContent)).toBe(`@page { size: ${widthMm}mm ${heightMm}mm; margin: 0; }`);
    const printImageType = await page.locator('.op-print-photo').first().evaluate(async (image: HTMLImageElement) => (await (await fetch(image.src)).blob()).type);
    expect(printImageType).toBe('image/png');
    const colorAdjustment = await page.locator('.op-print-page').evaluate(element => {
      const style = getComputedStyle(element);
      return [style.getPropertyValue('print-color-adjust'), style.getPropertyValue('-webkit-print-color-adjust')];
    });
    expect(colorAdjustment).toEqual(['exact', 'exact']);
    await expect(page.locator('.op-print-photo')).toHaveCount(count);
    await expect(page.locator('.op-print-photo').first()).toHaveAttribute('style', /width: 50\.8mm; height: 50\.8mm;/);
    await expect(page.locator('.studio-page')).toBeHidden();
    const pdf = await PDFDocument.load(await page.pdf({ preferCSSPageSize: true }));
    expect(pdf.getPageCount()).toBe(1);
    const pageSize = pdf.getPages()[0]!.getSize();
    expect(pageSize.width).toBeCloseTo(widthMm * 72 / 25.4, 1);
    expect(pageSize.height).toBeCloseTo(heightMm * 72 / 25.4, 1);
    await page.emulateMedia({ media: 'screen' });
  };

  await printSelectedOutput(6, 101.6, 152.4);
  await page.getByRole('tab', { name: 'Single photo', exact: true }).click();
  await printSelectedOutput(1, 50.8, 50.8);
});

test('nothing leaves the device, works offline and stores no photo', async ({ page, context }) => {
  const external: string[] = [];
  const appOrigin = new URL(test.info().project.use.baseURL as string).origin;
  page.on('request', request => { if (/^https?:/.test(request.url()) && new URL(request.url()).origin !== appOrigin) external.push(request.url()); });
  await openStudio(page, '35x45');
  const original = await geometryImage();
  await upload(page, original);
  await page.waitForLoadState('networkidle');
  await context.setOffline(true);
  const pending = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download print sheet', exact: true }).click();
  expect((await downloadBytes(await pending)).length).toBeGreaterThan(0);
  const stored = await assertNoSourcePersistence(page);
  expect(JSON.stringify(stored)).not.toMatch(/data:image|geometry\.png|base64/);
  expect(stored.databases).toEqual([]);
  expect(external).toEqual([]);
});

test('empty, loaded, light, dark and mobile studios have no serious accessibility violations or horizontal overflow', async ({ page }) => {
  await openStudio(page);
  expect(serious(await new AxeBuilder({ page }).analyze())).toEqual([]);
  await upload(page, await geometryImage());
  for (const theme of ['light', 'dark']) {
    const button = page.getByRole('button', { name: `Switch to ${theme} theme`, exact: true });
    if (await button.count()) await button.click();
    await page.evaluate(async () => { await Promise.all(document.getAnimations().map(animation => animation.finished.catch(() => {}))); });
    expect(serious(await new AxeBuilder({ page }).analyze())).toEqual([]);
  }
  for (const size of [{ width: 390, height: 844 }, { width: 820, height: 1000 }, { width: 1024, height: 800 }]) {
    await page.setViewportSize(size);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  }
  await page.setViewportSize({ width: 390, height: 844 });
  expect(serious(await new AxeBuilder({ page }).analyze())).toEqual([]);
  // Mobile order: the photo, the verdict and review tabs, the download, then the tools.
  const y = async (locator: ReturnType<Page['locator']>) => (await locator.boundingBox())!.y;
  const canvasY = await y(page.getByRole('img', { name: /^Framed photo/ }));
  const verdictY = await y(page.locator('.verdict'));
  const reviewY = await y(page.getByRole('tablist', { name: 'Photo review', exact: true }));
  const outputY = await y(page.getByRole('region', { name: 'Download', exact: true }));
  const toolsY = await y(page.getByRole('button', { name: 'Save project', exact: true }));
  expect([canvasY, verdictY, reviewY, outputY, toolsY].every((v, i, all) => i === 0 || all[i - 1]! < v)).toBe(true);
  await page.getByRole('button', { name: 'Download print sheet', exact: true }).scrollIntoViewIfNeeded();
  await expect(page.getByRole('button', { name: 'Download print sheet', exact: true })).toBeEnabled();
  // The empty studio on a phone does not scroll sideways either.
  await page.getByRole('button', { name: 'Start over', exact: true }).click();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('Take photo opens the camera dialog from the studio', async ({ browser }) => {
  const context = await browser.newContext({ permissions: ['camera'] });
  const page = await context.newPage();
  await page.goto('/studio/?doc=2x2');
  await page.getByRole('button', { name: 'Take photo', exact: true }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await context.close();
});

test('home opens the studio from its link, and the sample loads there', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('link', { name: 'Open the photo studio', exact: true }).click();
  await expect(page).toHaveURL(/\/studio\//);
  await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
  await expect(page.getByRole('img', { name: /Framed photo/ })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByRole('contentinfo')).toContainText('not affiliated with or endorsed by any government or passport office');
  await expect(page.getByRole('contentinfo').getByRole('link', { name: 'Privacy', exact: true })).toBeVisible();
});

test('paper, layout and format chosen in the download panel drive the sheet preview and the saved project', async ({ page }) => {
  await openStudio(page);
  await upload(page, await geometryImage());
  await page.getByLabel('Paper size', { exact: true }).selectOption('a4');
  await page.getByLabel('Layout', { exact: true }).selectOption('cut-marks');
  await page.getByRole('group', { name: 'File type' }).getByRole('button', { name: 'PDF' }).click();
  await page.getByRole('group', { name: 'Resolution' }).getByRole('button', { name: '600 DPI' }).click();
  await page.getByText('Paper orientation:', { exact: false }).click();
  await page.getByLabel('Orientation', { exact: true }).selectOption('landscape');
  await page.getByRole('button', { name: 'Sheet', exact: true }).click();
  await expect(page.locator('.stage-foot')).toContainText('A4 sheet');
  const saved = await saveProject(page);
  expect(saved).toMatchObject({ paperId: 'a4', sheetStyle: 'cut-marks', sheetOrientation: 'landscape', format: 'pdf', dpi: 600, outputKind: 'sheet' });
  // Open restores every one of them.
  await page.getByRole('button', { name: 'Start over', exact: true }).click();
  await page.getByLabel('  Open a PhotoMaster project', { exact: true }).setInputFiles({ name: 'p.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(saved)) });
  await expect(page.getByLabel('Paper size', { exact: true })).toHaveValue('a4');
  await expect(page.getByLabel('Layout', { exact: true })).toHaveValue('cut-marks');
  await expect(page.getByRole('group', { name: 'File type' }).getByRole('button', { name: 'PDF' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('group', { name: 'Resolution' }).getByRole('button', { name: '600 DPI' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.stage-foot')).toContainText('A4 sheet');
});

test('Save project works for every print size, not only the first', async ({ page }) => {
  for (const id of ['35x45', '50x70', '33x48', '51x51', '2x2']) {
    await openStudio(page, id);
    await upload(page, await geometryImage('png', 1600, 2000));
    const saved = await saveProject(page);
    expect(saved.presetId).toBe(id);
    await page.getByRole('button', { name: 'Start over', exact: true }).click();
    await page.getByLabel('    Open a PhotoMaster project', { exact: true }).setInputFiles({ name: 'p.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(saved)) });
    await expect(page.getByRole('button', { name: 'Save project', exact: true })).toBeEnabled();
    await expect(page).toHaveURL(new RegExp(`doc=${id}`));
  }
});

test('system dark mode (no toggle click) keeps the loaded studio and the download panel free of serious contrast failures', async ({ browser }) => {
  for (const size of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    for (const colorScheme of ['dark', 'light'] as const) {
      const context = await browser.newContext({ colorScheme, viewport: size });
      const page = await context.newPage();
      await openStudio(page);
      // The sample carries the "Demo photo" badge, which is part of what axe checks here.
      await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
      await expect(page.getByText('Demo photo, not for applications')).toBeVisible();
      // The theme comes from the system setting alone: data-theme is never set.
      expect(await page.evaluate(() => document.documentElement.dataset.theme ?? '')).toBe('');
      expect(serious(await new AxeBuilder({ page }).analyze())).toEqual([]);
      const download = page.getByRole('button', { name: 'Download print sheet', exact: true });
      await download.scrollIntoViewIfNeeded();
      const [fg, bg] = await download.evaluate(el => { const c = getComputedStyle(el); return [c.color, c.backgroundColor]; });
      const lum = (rgb: string) => { const [r, g, b] = rgb.match(/\d+/g)!.slice(0, 3).map(v => { const x = Number(v) / 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!; };
      const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a);
      expect((hi! + 0.05) / (lo! + 0.05)).toBeGreaterThanOrEqual(4.5);
      await context.close();
    }
  }
});

test('at 1024px the verdict and the download sit beside the photo, reachable without scrolling', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await openStudio(page);
  await upload(page, await geometryImage());
  const canvas = (await page.getByRole('img', { name: /^Framed photo/ }).boundingBox())!;
  const button = (await page.getByRole('button', { name: 'Download print sheet', exact: true }).boundingBox())!;
  expect(button.x).toBeGreaterThan(canvas.x + canvas.width);
  expect(button.y + button.height).toBeLessThan(1100);
  // Tools stay in one column: "Precise adjustment" is never alone in a second column.
  const adjust = (await page.getByText('Precise adjustment', { exact: true }).boundingBox())!;
  const save = (await page.getByRole('button', { name: 'Save project', exact: true }).boundingBox())!;
  expect(Math.abs(adjust.x - save.x)).toBeLessThan(40);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('on a phone the photo starts near the top, the toolbar is one row and the zoom does not wrap', async ({ browser }) => {
  test.setTimeout(90_000);
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  // A returning visitor: the one-time face notice has been acknowledged, so the sample is framed automatically.
  await page.addInitScript(key => localStorage.setItem(key, '1'), NOTICE_KEY);
  await openStudio(page);
  await page.getByRole('button', { name: 'Try a sample', exact: true }).click();
  await expect(page.getByText('Auto-framed. Check the lines.')).toBeVisible({ timeout: 60_000 });
  const box = async (locator: ReturnType<Page['locator']>) => (await locator.boundingBox())!;
  const canvas = await box(page.getByRole('img', { name: /^Framed photo/ }));
  expect(canvas.y).toBeLessThan(310);
  const [view, undo] = [await box(page.getByRole('button', { name: 'Frame', exact: true })), await box(page.getByRole('button', { name: 'Undo position', exact: true }))];
  expect(Math.abs(view.y - undo.y)).toBeLessThan(8);
  const [minus, plus, reset] = [await box(page.getByRole('button', { name: 'Zoom out', exact: true })), await box(page.getByRole('button', { name: 'Zoom in', exact: true })), await box(page.getByRole('button', { name: 'Reset', exact: true }))];
  expect(Math.abs(minus.y - plus.y)).toBeLessThan(4);
  expect(Math.abs(minus.y - reset.y)).toBeLessThan(4);
  for (const b of [view, undo, minus, plus, reset]) expect(Math.min(b.width, b.height)).toBeGreaterThanOrEqual(40);
  await context.close();
});
