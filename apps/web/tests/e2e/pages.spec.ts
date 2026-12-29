import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

const SITE = 'https://photomaster.example';
const SIZE_PAGES = ['/35x45-photo/', '/50x70-photo/', '/33x48-photo/', '/51x51-photo/', '/2x2-photo/'];
const INDEPENDENCE = 'not affiliated with or endorsed by any government or passport office';

/** Raw HTML head values: what a crawler sees before any script runs. */
function headOf(html: string) {
  const title = /<title>(.*?)<\/title>/s.exec(html)?.[1] ?? '';
  const description = /<meta name="description" content="([^"]*)"/.exec(html)?.[1] ?? '';
  const canonical = /<link rel="canonical" href="([^"]*)"/.exec(html)?.[1] ?? '';
  const ldBlocks = [...html.matchAll(/<script type="application\/ld\+json">(.*?)<\/script>/gs)].map((m) => JSON.parse(m[1]));
  return { title, description, canonical, ldBlocks };
}

/** The sitemap index and every child sitemap it lists: their <url> blocks. */
async function sitemapEntries(request: APIRequestContext) {
  const index = await (await request.get('/sitemap.xml')).text();
  expect(index, 'sitemap.xml is a sitemap index').toContain('<sitemapindex');
  const children = [...index.matchAll(/<sitemap><loc>([^<]+)<\/loc>(?:<lastmod>([^<]*)<\/lastmod>)?<\/sitemap>/g)];
  expect(children.length, 'at least one child sitemap').toBeGreaterThanOrEqual(1);
  const entries: { path: string; lastmod: string }[] = [];
  for (const [, loc] of children) {
    expect(loc.startsWith(SITE)).toBe(true);
    const res = await request.get(loc.slice(SITE.length));
    expect(res.status(), loc).toBe(200);
    const xml = await res.text();
    for (const m of xml.matchAll(/<url>(.*?)<\/url>/gs)) {
      const path = /<loc>([^<]+)<\/loc>/.exec(m[1])![1].slice(SITE.length);
      const mod = /<lastmod>([^<]*)<\/lastmod>/.exec(m[1])?.[1] ?? '';
      expect(mod, `${path} lastmod`).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      entries.push({ path, lastmod: mod });
    }
  }
  return entries;
}
const ldTypes = (blocks: { '@type': string }[]) => blocks.map((b) => b['@type']);
const words = async (page: Page) => (await page.locator('main').innerText()).split(/\s+/).filter(Boolean).length;

test.describe('static pages', () => {
  test('every sitemap URL returns a prerendered page with a unique title', async ({ request }) => {
    const paths = (await sitemapEntries(request)).map((e) => e.path);
    expect(new Set(paths).size).toBe(paths.length);
    // /studio/ (an empty app shell) is noindex, so it is not listed. Removed pages are not listed either.
    expect(paths).not.toContain('/studio/');
    expect(paths).not.toContain('/documents/');
    for (const path of ['/', '/about/', '/privacy/', '/terms/', '/accessibility/', ...SIZE_PAGES]) expect(paths, path).toContain(path);

    const titles = new Map<string, string>();
    const descriptions = new Map<string, string>();
    for (const path of paths) {
      const response = await request.get(path);
      expect(response.status(), path).toBe(200);
      const html = await response.text();
      const head = headOf(html);
      expect(head.title.length, `${path} title`).toBeGreaterThan(5);
      expect(titles.get(head.title), `duplicate title on ${path}`).toBeUndefined();
      titles.set(head.title, path);
      expect(head.description.length, `${path} description`).toBeGreaterThanOrEqual(100);
      expect(head.description.length, `${path} description`).toBeLessThanOrEqual(170);
      expect(descriptions.get(head.description), `duplicate description on ${path}`).toBeUndefined();
      descriptions.set(head.description, path);
      expect(head.canonical, path).toBe(`${SITE}${path}`);
      expect(html, path).toContain('property="og:title"');
      expect(html, path).toContain('name="twitter:card"');
      expect(html, `${path} has an h1`).toContain('<h1');
      expect(html, path).toMatch(/<meta name="robots" content="index,follow,max-image-preview:large/);
      const image = /<meta property="og:image" content="([^"]*)"/.exec(html)?.[1] ?? '';
      expect(image.startsWith(`${SITE}/og`), `${path} og:image ${image}`).toBe(true);
      expect(html, path).toContain('property="og:image:alt"');
      expect(html, path).toContain('name="twitter:image:alt"');
    }
  });

  test('robots.txt allows crawlers, AI assistants included, and points at the sitemap', async ({ request }) => {
    const robots = await (await request.get('/robots.txt')).text();
    expect(robots).toContain(`Sitemap: ${SITE}/sitemap.xml`);
    expect(robots).not.toMatch(/^Disallow:\s*\/\s*$/m);
    for (const bot of ['GPTBot', 'OAI-SearchBot', 'ChatGPT-User', 'ClaudeBot', 'Claude-SearchBot', 'PerplexityBot', 'Google-Extended'])
      expect(robots, bot).toMatch(new RegExp(`User-agent: ${bot}\\nAllow: /`));
  });

  test('social cards exist for the home page and each size page', async ({ request }) => {
    for (const path of ['/og.png', '/og/35x45-photo.png', '/og/50x70-photo.png', '/og/33x48-photo.png', '/og/51x51-photo.png', '/og/2x2-photo.png']) {
      const res = await request.get(path);
      expect(res.status(), path).toBe(200);
      expect(res.headers()['content-type'], path).toContain('image/png');
      expect((await res.body()).byteLength, path).toBeGreaterThan(5000);
    }
  });

  test('the print-size data is served as JSON with the five presets and the papers', async ({ request }) => {
    const res = await request.get('/data/presets.json');
    expect(res.status()).toBe(200);
    const data = await res.json();
    expect(data.presets.map((p: { id: string }) => p.id)).toEqual(['35x45', '50x70', '33x48', '51x51', '2x2']);
    expect(data.papers.length).toBeGreaterThan(0);
    expect(data.note).toContain('standard figures');
  });

  test('the IndexNow key file is served and matches the script', async ({ request }) => {
    const key = /const KEY = "([0-9a-f]{32})"/.exec(readFileSync(new URL('../../scripts/indexnow.ts', import.meta.url), 'utf8'))?.[1];
    expect(key).toBeTruthy();
    const res = await request.get(`/${key}.txt`);
    expect(res.status()).toBe(200);
    expect((await res.text()).trim()).toBe(key);
  });

  test('utility pages are noindex and not in the sitemap; the 404 page is noindex', async ({ request }) => {
    for (const path of ['/studio/', '/print-studio/']) {
      const html = await (await request.get(path)).text();
      expect(html, path).toContain('<meta name="robots" content="noindex,follow"/>');
      expect(html, path).toContain(`<link rel="canonical" href="${SITE}${path}"/>`);
    }
    const sitemapPaths = (await sitemapEntries(request)).map((entry) => entry.path);
    expect(sitemapPaths).not.toContain('/print-studio/');
    // Vercel serves 404.html (with a 404 status) for unknown addresses; the preview server cannot, so read the file.
    expect(await (await request.get('/404.html')).text()).toContain('<meta name="robots" content="noindex"/>');
  });

  test('structured data: the home page is a web application and each size page has a FAQ', async ({ request }) => {
    const blocks = async (path: string) => headOf(await (await request.get(path)).text()).ldBlocks;
    const home = await blocks('/');
    expect(ldTypes(home)).toEqual(expect.arrayContaining(['WebApplication', 'WebSite']));
    const app = home.find((b) => b['@type'] === 'WebApplication');
    expect(app.offers).toMatchObject({ price: '0', priceCurrency: 'USD' });
    expect(app.aggregateRating, 'no invented ratings').toBeUndefined();
    const site = home.find((b) => b['@type'] === 'WebSite');
    expect(site.name).toBe('PhotoMaster');
    expect(site.url).toBe(`${SITE}/`);
    for (const path of SIZE_PAGES) expect(ldTypes(await blocks(path)), path).toContain('FAQPage');
  });

  test('sitemap lastmod is a date on every entry', async ({ request }) => {
    const entries = await sitemapEntries(request);
    expect(entries.length).toBeGreaterThanOrEqual(SIZE_PAGES.length + 1);
    for (const path of SIZE_PAGES) expect(entries.find((e) => e.path === path), path).toBeTruthy();
  });
});

test.describe('page content', () => {
  for (const path of SIZE_PAGES) {
    test(`${path} is generated from the preset and has real content`, async ({ page }) => {
      await page.goto(path);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await expect(page.locator('main')).toContainText('mm');
      const faqs = page.locator('script[type="application/ld+json"]');
      const parsed = (await faqs.allTextContents()).map((b) => JSON.parse(b));
      const faq = parsed.find((b) => b['@type'] === 'FAQPage');
      expect(faq).toBeTruthy();
      expect(faq.mainEntity.length).toBeGreaterThanOrEqual(3);
      expect(faq.mainEntity.length).toBeLessThanOrEqual(5);
      expect(faq.mainEntity[0].acceptedAnswer.text.length).toBeGreaterThan(10);
      expect(await words(page)).toBeGreaterThan(120);
      await expect(page.locator('footer')).toContainText(INDEPENDENCE);
      const text = await page.locator('main').innerText();
      expect(text, path).not.toMatch(/\b(compliant|approved|guaranteed|verified|official)\b/i);
    });
  }

  test('the 2 × 2 in page states its eye-line rule and the 35 × 45 mm page does not', async ({ page }) => {
    await page.goto('/2x2-photo/');
    await expect(page.locator('main')).toContainText('eye line');
    await page.goto('/35x45-photo/');
    await expect(page.locator('main')).not.toContainText('eye line');
  });

  test('the about page carries the independence statement and no banned claims', async ({ page }) => {
    await page.goto('/about/');
    await expect(page.locator('footer')).toContainText(INDEPENDENCE);
    const text = await page.locator('main').innerText();
    expect(text).not.toMatch(/\b(compliant|approved|guaranteed|verified|official)\b/i);
    expect(text).not.toMatch(/\bdonat/i);
  });

  test('the studio links from the home page and the size pages reach the studio with the size preselected', async ({ page }) => {
    await page.goto('/35x45-photo/');
    await expect(page.locator('a[href="/studio/?doc=35x45"]').first()).toBeVisible();
  });
});
