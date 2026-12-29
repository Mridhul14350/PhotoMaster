import { expect, test, type Page, type Route } from "@playwright/test";

const PORT = 43871;
const API = `http://127.0.0.1:${PORT}`;
const TOKEN = "synthetic-session-token";
const PREVIEW =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='24' height='32'%3E%3Crect width='24' height='32' fill='%23c76d4b'/%3E%3Ccircle cx='12' cy='11' r='6' fill='%23f1c8a9'/%3E%3Cpath d='M3 32a9 9 0 0118 0' fill='%23446550'/%3E%3C/svg%3E";
const SETTINGS = {
  printerName: "Synthetic Printer",
  paperSizeId: "4x6",
  widthMm: 101.6,
  heightMm: 152.4,
  fitMode: "fit",
  mediaTypeId: "matte",
  qualityId: "high",
  borderless: false,
  profileId: "profile-1",
  renderingIntent: "perceptual",
  colorOwner: "driver",
} as const;

type FakeOptions = {
  failExchanges?: number;
  previewDelayMs?: number;
};

async function fakeLoopback(page: Page, options: FakeOptions = {}) {
  let failuresLeft = options.failExchanges ?? 0;
  const requests: { url: string; method: string; headers: Record<string, string>; body: string }[] = [];

  await page.route(`${API}/**`, async (route: Route) => {
    const request = route.request();
    const url = new URL(request.url());
    const method = request.method();
    const headers = request.headers();
    const body = request.postData() ?? "";
    requests.push({ url: `${url.pathname}${url.search}`, method, headers, body });

    const cors = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "GET, POST, PUT, OPTIONS",
      "access-control-allow-headers": "content-type, x-session-token",
    };
    if (method === "OPTIONS") {
      await route.fulfill({ status: 204, headers: cors });
      return;
    }

    if (url.pathname === "/api/session/exchange" && method === "POST") {
      if (failuresLeft > 0) {
        failuresLeft--;
        await route.fulfill({
          status: 403,
          headers: cors,
          contentType: "application/json",
          body: JSON.stringify({ error: { code: "HANDOFF_REJECTED", message: "The local handoff was rejected." } }),
        });
      } else {
        await route.fulfill({
          status: 200,
          headers: cors,
          contentType: "application/json",
          body: JSON.stringify({ sessionToken: TOKEN, expiresAt: "2099-01-01T00:00:00Z" }),
        });
      }
      return;
    }

    if (headers["x-session-token"] !== TOKEN) {
      await route.fulfill({ status: 401, headers: cors, contentType: "application/json", body: "{}" });
      return;
    }

    if (url.pathname === "/api/printers") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify([{ name: "Synthetic Printer", isDefault: true }]),
      });
    } else if (url.pathname.endsWith("/capabilities")) {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          paperSizes: [{ id: "4x6", label: "4 × 6 in" }],
          mediaTypes: [{ id: "matte", label: "Matte" }],
          qualityLevels: [{ id: "high", label: "High" }],
          supportsBorderless: false,
          colorOwners: ["app", "driver"],
        }),
      });
    } else if (url.pathname.endsWith("/settings")) {
      await route.fulfill({ status: 200, headers: cors, contentType: "application/json", body: JSON.stringify(SETTINGS) });
    } else if (url.pathname === "/api/profiles") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify([{ id: "profile-1", name: "Synthetic matte profile", printerName: "Synthetic Printer", paperName: "Matte" }]),
      });
    } else if (url.pathname === "/api/presets" || url.pathname === "/api/logs/prints") {
      await route.fulfill({ status: 200, headers: cors, contentType: "application/json", body: "[]" });
    } else if (url.pathname === "/api/dialogs/open-image" && method === "POST") {
      await route.fulfill({ status: 200, headers: cors, contentType: "application/json", body: JSON.stringify({ id: "synthetic-image" }) });
    } else if (url.pathname === "/api/images/synthetic-image") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          id: "synthetic-image",
          fileName: "synthetic-photo.svg",
          widthPx: 1200,
          heightPx: 1800,
          colorMode: "RGB",
          bitDepth: 8,
          embeddedProfileName: null,
        }),
      });
    } else if (url.pathname.endsWith("/preview") && method === "POST") {
      if (options.previewDelayMs) await new Promise((resolve) => setTimeout(resolve, options.previewDelayMs));
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          previewDataUrl: PREVIEW,
          ppi: 180,
          gamutWarnings: ["Synthetic patterned gamut warning"],
          warnings: [],
          settingsRevision: JSON.parse(body).fitMode,
        }),
      });
    } else if (url.pathname === "/api/print/jobs" && method === "POST") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({ id: "synthetic-job", status: "completed", progressPercent: 100, canCancel: false }),
      });
    } else if (url.pathname === "/api/print/jobs/synthetic-job") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({ id: "synthetic-job", status: "completed", progressPercent: 100, canCancel: false }),
      });
    } else {
      await route.fulfill({ status: 404, headers: cors, contentType: "application/json", body: "{}" });
    }
  });
  return requests;
}

async function openWithHandoff(page: Page, handoff = "synthetic-ticket") {
  await page.goto(`/print-studio/#port=${PORT}&handoff=${handoff}`);
}

test("header opens the public Print Studio and marks the current page", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Print Studio" }).click();
  await expect(page).toHaveURL(/\/print-studio\/$/);
  await expect(page.getByRole("heading", { name: "Print Studio", level: 1 })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Main navigation" }).getByText("Print Studio")).toHaveAttribute(
    "aria-current",
    "page",
  );
});

test("Print Studio starts disconnected and never uses browser printing", async ({ page }) => {
  await page.addInitScript(() => {
    (window as Window & { __browserPrintCalls?: number }).__browserPrintCalls = 0;
    window.print = () => {
      (window as Window & { __browserPrintCalls?: number }).__browserPrintCalls!++;
    };
  });
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await expect(page.getByRole("status")).toContainText(/not connected|disconnected/i);
  await expect(page.getByRole("button", { name: "Print photo" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Open Print Agent" })).toBeVisible();
  expect(requests).toEqual([]);
  expect(await page.evaluate(() => (window as Window & { __browserPrintCalls?: number }).__browserPrintCalls)).toBe(0);
});

test("valid agent handoff connects through mocked loopback API without sending a photo to the site", async ({ page }) => {
  const requests = await fakeLoopback(page);
  const sitePosts: string[] = [];
  page.on("request", (request) => {
    if (request.url().startsWith("http://127.0.0.1:4421/") && request.method() === "POST") {
      sitePosts.push(request.url());
    }
  });
  await openWithHandoff(page);
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
  await expect.poll(() => page.evaluate(() => window.location.hash)).toBe("");
  await expect(page).not.toHaveURL(/synthetic-ticket/);
  await page.getByRole("button", { name: "Choose photo" }).click();
  await expect(page.getByText("synthetic-photo.svg")).toBeVisible();
  await expect(page.getByRole("img", { name: /print preview/i })).toBeVisible();
  expect(sitePosts).toEqual([]);
  expect(requests.some((request) => request.url === "/api/session/exchange" && request.headers["x-session-token"])).toBe(false);
  expect(requests.filter((request) => request.url !== "/api/session/exchange").every((request) =>
    request.headers["x-session-token"] === TOKEN)).toBe(true);
});

test("invalid handoff and local API failures remain disconnected and recoverable", async ({ page }) => {
  const requests = await fakeLoopback(page, { failExchanges: 1 });
  await page.goto(`/print-studio/#port=${PORT}&port=${PORT}&handoff=duplicate`);
  await expect(page.getByRole("heading", { name: "Local Print Agent: disconnected" })).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.location.hash)).toBe("");
  expect(requests).toEqual([]);

  await openWithHandoff(page, "rejected-ticket");
  await expect(page.getByRole("status")).toContainText(/rejected|could not connect|unavailable/i);
  await expect(page.getByRole("button", { name: "Open Print Agent" })).toBeEnabled();

  await page.clock.install();
  await page.getByRole("button", { name: "Open Print Agent" }).click();
  await expect(page.getByRole("heading", { name: "Local Print Agent: connecting" })).toBeVisible();
  await page.clock.fastForward(30_000);
  await expect(page.getByRole("status")).toContainText(/still waiting|not connected|disconnected/i);
  await expect(page.getByRole("button", { name: "Open Print Agent" })).toBeEnabled();

  await openWithHandoff(page, "valid-after-timeout");
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
  expect(requests.filter((request) => request.url === "/api/session/exchange")).toHaveLength(2);
});

test("print readiness requires a current preview and supported settings", async ({ page }) => {
  const requests = await fakeLoopback(page, { previewDelayMs: 250 });
  await openWithHandoff(page);
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
  const printButton = page.getByRole("button", { name: "Print photo" });
  await expect(printButton).toBeDisabled();
  await page.getByRole("button", { name: "Choose photo" }).click();
  await expect(page.getByText(/preview updating/i)).toBeVisible();
  await expect(printButton).toBeDisabled();
  await expect(page.getByText(/below the 240 PPI guideline/i)).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /borderless/i })).toBeDisabled();
  await expect(printButton).toBeEnabled();

  await page.getByLabel("Fit mode").selectOption("fill");
  await expect(page.getByText(/preview updating/i)).toBeVisible();
  await expect(printButton).toBeDisabled();
  await expect(printButton).toBeEnabled();
  expect(requests.filter((request) => request.url.endsWith("/preview"))).toHaveLength(2);
});

test("Print Studio remains keyboard usable, responsive, and readable in dark mode", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/print-studio/");
  await page.keyboard.press("Tab");
  await expect(page.locator(".skip-link")).toBeFocused();
  await expect(page.getByRole("button", { name: "Open Print Agent" })).toBeVisible();
  await page.locator(".icon-button").click();
  await expect.poll(() => page.locator("html").getAttribute("data-theme")).toBe("dark");

  const viewport = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    background: getComputedStyle(document.documentElement).backgroundColor,
  }));
  expect(viewport.scrollWidth).toBeLessThanOrEqual(viewport.width);
  expect(viewport.background).not.toBe("rgba(0, 0, 0, 0)");
  await page.screenshot({ path: "test-results/print-studio-mobile-dark.png", fullPage: true });

  await page.setViewportSize({ width: 1280, height: 900 });
  const desktop = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(desktop.scrollWidth).toBeLessThanOrEqual(desktop.width);
});

test("prerender gives Print Studio unique noindex metadata and omits it from the sitemap", async ({ request }) => {
  const response = await request.get("/print-studio/");
  expect(response.status()).toBe(200);
  const html = await response.text();
  const title = /<title>(.*?)<\/title>/s.exec(html)?.[1] ?? "";
  const description = /<meta name="description" content="([^"]*)"/.exec(html)?.[1] ?? "";
  expect(title).toContain("Photo Print Studio");
  expect(description.length).toBeGreaterThan(40);
  expect(html).toContain('<meta name="robots" content="noindex,follow"/>');
  expect(html).toContain('<link rel="canonical" href="https://photomaster.example/print-studio/"/>');

  const index = await (await request.get("/sitemap.xml")).text();
  const childPaths = [...index.matchAll(/<sitemap><loc>([^<]+)<\/loc>/g)]
    .map(([, loc]) => new URL(loc, "https://photomaster.example").pathname);
  const sitemapXml = (await Promise.all(childPaths.map(async (path) =>
    (await request.get(path)).text()))).join("\n");
  expect(sitemapXml).not.toContain("/print-studio/");
});
