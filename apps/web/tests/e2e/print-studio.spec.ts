import { expect, test, type FileChooser, type Page, type Route } from "@playwright/test";

const PORT = 43871;
const API = `http://127.0.0.1:${PORT}`;
const TOKEN = "synthetic-connection-token-with-at-least-32-characters";
const STORAGE_KEY = "photomaster.printAgentConnection.v1";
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
  colorModeId: null,
  margins: { topMm: 0, rightMm: 0, bottomMm: 0, leftMm: 0 },
} as const;

type FakeOptions = {
  failRequests?: number;
  previewDelayMs?: number;
  failedPreviewImageId?: string;
  failedUploads?: string[];
  failedJobs?: number[];
  unknownJobs?: number[];
  pendingJobs?: boolean;
  borderlessCapabilities?: boolean;
  contextualBorderless?: boolean;
  contextualPreset?: boolean;
  highSpeedCapabilities?: boolean;
  contextualHighSpeed?: boolean;
  colorModeCapabilities?: boolean;
  monochromeOnly?: boolean;
  contextualColorMode?: boolean;
  initialColorModeId?: string;
  landscapePhoto?: boolean;
  secondPrinterColorModeId?: string;
  failedSettingsSaves?: number[];
  settingsSaveDelayMs?: number;
  firstSettingsSaveDelayMs?: number;
  holdJobs?: boolean;
};

async function fakeLoopback(page: Page, options: FakeOptions = {}) {
  let failuresLeft = options.failRequests ?? 0;
  let uploadNumber = 0;
  let jobNumber = 0;
  let settingsSaveNumber = 0;
  const printerSettings: Record<string, Record<string, unknown>> = {
    "Synthetic Printer": {
      ...SETTINGS,
      ...(options.initialColorModeId ? {
        mediaTypeId: "glossy",
        colorModeId: options.initialColorModeId,
      } : {}),
    },
    ...(options.secondPrinterColorModeId ? {
      "Secondary Printer": {
        ...SETTINGS,
        printerName: "Secondary Printer",
        colorModeId: options.secondPrinterColorModeId,
      },
    } : {}),
  };
  const failedUploads = new Set(options.failedUploads ?? []);
  const jobs = new Map<string, {
    status: "queued" | "printing" | "paused" | "completed" | "failed" | "cancelled" | "unknown";
    errorMessage?: string;
  }>();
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
      "access-control-allow-headers": "content-type, authorization, x-photo-filename",
    };
    if (method === "OPTIONS") {
      await route.fulfill({ status: 204, headers: cors });
      return;
    }

    if (headers.authorization !== `Bearer ${TOKEN}`) {
      await route.fulfill({
        status: 401,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "CONNECTION_TOKEN_INVALID", message: "The connection token is invalid." },
        }),
      });
      return;
    }
    if (failuresLeft > 0) {
      failuresLeft--;
      await route.fulfill({
        status: 503,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          error: { code: "AGENT_BUSY", message: "The local Print Agent is busy." },
        }),
      });
      return;
    }

    if (url.pathname === "/api/photo-sizes") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify([
          { id: "35x45", label: "35 × 45 mm", widthMm: 35, heightMm: 45 },
          { id: "50x70", label: "50 × 70 mm", widthMm: 50, heightMm: 70 },
          { id: "33x48", label: "33 × 48 mm", widthMm: 33, heightMm: 48 },
          { id: "51x51", label: "51 × 51 mm", widthMm: 51, heightMm: 51 },
          { id: "2x2", label: "2 × 2 in (50.8 × 50.8 mm)", widthMm: 50.8, heightMm: 50.8 },
        ]),
      });
    } else if (url.pathname === "/api/printers") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify([
          { name: "Synthetic Printer", isDefault: true },
          ...(options.secondPrinterColorModeId
            ? [{ name: "Secondary Printer", isDefault: false }]
            : []),
        ]),
      });
    } else if (url.pathname.endsWith("/capabilities")) {
      const capabilityPaper = url.searchParams.get("paperSizeId");
      const capabilityMedia = url.searchParams.get("mediaTypeId");
      const supportsBorderless = options.contextualBorderless
        ? capabilityPaper === "4x6" && capabilityMedia === "glossy"
        : options.borderlessCapabilities === true &&
          capabilityPaper === "4x6" &&
          capabilityMedia === "matte";
      const supportsHighSpeed = options.highSpeedCapabilities === true &&
        (!options.contextualHighSpeed ||
          (capabilityPaper === "4x6" && capabilityMedia === "matte"));
      const supportsColorMode = options.colorModeCapabilities === true &&
        (!options.contextualColorMode ||
          (capabilityPaper === "4x6" && capabilityMedia === "matte"));
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          paperSizes: [{ id: "4x6", label: "4 × 6 in" }],
          mediaTypes: [
            { id: "matte", label: "Matte" },
            ...(options.borderlessCapabilities || options.contextualBorderless || options.contextualHighSpeed || options.contextualColorMode
              ? [{ id: "glossy", label: "Glossy" }]
              : []),
          ],
          qualityLevels: [
            { id: "high", label: "Driver quality -4", semanticLabel: "High Quality" },
            { id: "custom", label: "Driver custom quality" },
          ],
          supportsBorderless,
          ...(supportsBorderless ? {
            borderlessPaperSizeId: capabilityPaper ?? "4x6",
            borderlessMediaTypeId: capabilityMedia ?? "matte",
            borderlessExpansions: [
              { id: "driver-expansion-middle", label: "Middle", amountMm: 1.25 },
            ],
            defaultBorderlessExpansionId: "driver-expansion-middle",
            borderlessDefault: false,
          } : {}),
          ...(supportsHighSpeed ? {
            highSpeed: {
              enabledOptionId: "driver-high-speed-on",
              disabledOptionId: "driver-high-speed-off",
              defaultEnabled: false,
            },
          } : {}),
          ...(supportsColorMode ? {
            colorMode: {
              modes: [
                { id: "driver-color", label: "Color", semanticLabel: "Color" },
                { id: "driver-black-and-white", label: "Grayscale", semanticLabel: "Black and white" },
                { id: "driver-monochrome", label: "Monochrome", semanticLabel: "Black and white" },
              ],
              defaultModeId: "driver-color",
            },
          } : options.monochromeOnly ? {
            colorMode: {
              modes: [
                { id: "driver-black-and-white", label: "Monochrome", semanticLabel: "Black and white" },
              ],
              defaultModeId: "driver-black-and-white",
            },
          } : {}),
          colorOwners: ["app", "driver"],
        }),
      });
    } else if (url.pathname.endsWith("/settings")) {
      const printerName = decodeURIComponent(url.pathname.split("/").at(-2) ?? "");
      const currentSettings = printerSettings[printerName];
      if (!currentSettings) {
        await route.fulfill({ status: 404, headers: cors, contentType: "application/json", body: "{}" });
        return;
      }
      if (method === "PUT") {
        settingsSaveNumber++;
        if (settingsSaveNumber === 1 && options.firstSettingsSaveDelayMs) {
          await new Promise((resolve) => setTimeout(resolve, options.firstSettingsSaveDelayMs));
        }
        if (options.failedSettingsSaves?.includes(settingsSaveNumber)) {
          if (options.settingsSaveDelayMs) {
            await new Promise((resolve) => setTimeout(resolve, options.settingsSaveDelayMs));
          }
          await route.fulfill({
            status: 400,
            headers: cors,
            contentType: "application/json",
            body: JSON.stringify({
              error: {
                code: "UNSUPPORTED_PRINT_SETTINGS",
                message: "The selected color mode is not supported for the selected paper and media.",
              },
            }),
          });
          return;
        }
        printerSettings[printerName] = JSON.parse(body);
        await route.fulfill({ status: 204, headers: cors });
      } else {
        await route.fulfill({
          status: 200,
          headers: cors,
          contentType: "application/json",
          body: JSON.stringify(currentSettings),
        });
      }
    } else if (url.pathname === "/api/profiles") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify([{
          id: "profile-1",
          name: "Synthetic matte profile",
          printerName: "Synthetic Printer",
          paperName: "Matte",
        }]),
      });
    } else if (url.pathname === "/api/presets") {
      const presets = options.contextualPreset
        ? [{
          id: "glossy-preset",
          name: "Glossy preset",
          settings: { ...SETTINGS, mediaTypeId: "glossy" },
        }]
        : [];
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify(presets),
      });
    } else if (url.pathname === "/api/logs/prints") {
      await route.fulfill({ status: 200, headers: cors, contentType: "application/json", body: "[]" });
    } else if (url.pathname === "/api/images" && method === "POST") {
      const fileName = decodeURIComponent(headers["x-photo-filename"] ?? "");
      if (failedUploads.has(fileName)) {
        failedUploads.delete(fileName);
        await route.fulfill({
          status: 422,
          headers: cors,
          contentType: "application/json",
          body: JSON.stringify({ error: { code: "INVALID_IMAGE", message: "Synthetic invalid image." } }),
        });
        return;
      }
      const imageId = `synthetic-image-${++uploadNumber}`;
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({ id: imageId }),
      });
    } else if (/^\/api\/images\/synthetic-image-\d+$/.test(url.pathname)) {
      const imageId = url.pathname.split("/").at(-1)!;
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          id: imageId,
          fileName: "synthetic-photo.svg",
          widthPx: options.landscapePhoto ? 1800 : 1200,
          heightPx: options.landscapePhoto ? 1200 : 1800,
          colorMode: "RGB",
          bitDepth: 8,
          embeddedProfileName: null,
        }),
      });
    } else if (url.pathname.endsWith("/preview") && method === "POST") {
      if (
        options.failedPreviewImageId &&
        url.pathname === `/api/images/${options.failedPreviewImageId}/preview`
      ) {
        await route.fulfill({
          status: 503,
          headers: cors,
          contentType: "application/json",
          body: JSON.stringify({
            error: { code: "PREVIEW_UNAVAILABLE", message: "Synthetic preview failure." },
          }),
        });
        return;
      }
      if (options.previewDelayMs) {
        await new Promise((resolve) => setTimeout(resolve, options.previewDelayMs));
      }
      const previewBody = JSON.parse(body);
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          previewDataUrl: PREVIEW,
          ...(previewBody.sheet ? {
            previewPages: [PREVIEW, PREVIEW],
            layout: {
              orientation: "portrait",
              style: "edge-to-edge",
              fill: "centred",
              capacity: 8,
              photosPerPage: 1,
              photoCount: previewBody.photos.length,
              pageCount: previewBody.photos.length,
              widthMm: 101.6,
              heightMm: 152.4,
              marginMm: 0,
              gapMm: 0,
              placements: [],
            },
          } : {}),
          ppi: 180,
          gamutWarnings: ["Synthetic patterned gamut warning"],
          warnings: [
            "Printer hard margins are unknown; content near the paper edge may be clipped.",
          ],
          hardMarginsMm: null,
          settingsRevision: JSON.parse(body).settings.fitMode,
        }),
      });
    } else if (url.pathname === "/api/print/queue" && method === "GET") {
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify([...jobs.entries()]
          .filter(([, job]) => ["queued", "printing", "paused", "unknown"].includes(job.status))
          .map(([id, job]) => ({
            id,
            status: job.status,
            progressPercent: job.status === "queued" ? 0 : 50,
            canCancel: ["queued", "printing", "paused"].includes(job.status),
            canPause: ["queued", "printing"].includes(job.status),
            canResume: job.status === "paused",
            printerName: "Synthetic Printer",
            imageSummary: "synthetic-photo.svg",
            createdAt: "2030-01-01T00:00:00.000Z",
            submittedAt: "2030-01-01T00:00:01.000Z",
          }))),
      });
    } else if (url.pathname === "/api/print/jobs" && method === "POST") {
      const id = `synthetic-job-${++jobNumber}`;
      const status = options.pendingJobs
        ? "queued"
        : options.failedJobs?.includes(jobNumber)
          ? "failed"
          : options.unknownJobs?.includes(jobNumber) ? "unknown" : "completed";
      jobs.set(id, {
        status,
        ...(status === "failed" ? { errorMessage: "Synthetic print failure." } : {}),
      });
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          id,
          status,
          progressPercent: status === "queued" ? 0 : 100,
          canCancel: false,
          ...(status === "failed" ? { errorMessage: "Synthetic print failure." } : {}),
        }),
      });
    } else if (/^\/api\/print\/jobs\/synthetic-job-\d+\/(pause|resume|cancel)$/.test(url.pathname) && method === "POST") {
      const [, id, action] = /^\/api\/print\/jobs\/(synthetic-job-\d+)\/(pause|resume|cancel)$/.exec(url.pathname)!;
      const job = jobs.get(id)!;
      job.status = action === "pause" ? "paused" : action === "resume" ? "printing" : "cancelled";
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          id,
          status: job.status,
          progressPercent: 50,
          canCancel: ["queued", "printing", "paused"].includes(job.status),
          canPause: ["queued", "printing"].includes(job.status),
          canResume: job.status === "paused",
          printerName: "Synthetic Printer",
          imageSummary: "synthetic-photo.svg",
          createdAt: "2030-01-01T00:00:00.000Z",
          submittedAt: "2030-01-01T00:00:01.000Z",
        }),
      });
    } else if (/^\/api\/print\/jobs\/synthetic-job-\d+$/.test(url.pathname)) {
      const id = url.pathname.split("/").at(-1)!;
      const job = jobs.get(id)!;
      if (job.status === "queued" && !options.holdJobs) {
        const number = Number(id.split("-").at(-1));
        job.status = options.failedJobs?.includes(number) ? "failed" : "completed";
        if (job.status === "failed") job.errorMessage = "Synthetic print failure.";
      }
      await route.fulfill({
        status: 200,
        headers: cors,
        contentType: "application/json",
        body: JSON.stringify({
          id,
          status: job.status,
          progressPercent: 100,
          canCancel: false,
          ...(job.errorMessage ? { errorMessage: job.errorMessage } : {}),
        }),
      });
    } else {
      await route.fulfill({ status: 404, headers: cors, contentType: "application/json", body: "{}" });
    }
  });
  return requests;
}

async function connectWithConfiguredAgent(page: Page) {
  await page.getByLabel("Print Agent API URL").fill(API);
  await page.getByLabel("Connection token").fill(TOKEN);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
}

async function choosePhotos(page: Page, files: Parameters<FileChooser["setFiles"]>[0]) {
  const chooserPromise = page.waitForEvent("filechooser");
  await page.locator(".print-preview-panel .print-panel-heading button").click();
  await (await chooserPromise).setFiles(files);
}

async function uploadBatch(page: Page) {
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready", "ready"]);
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
}

test("quality uses semantic labels only when the driver reports them", async ({ page }) => {
  await page.goto("/print-studio/");
  await fakeLoopback(page);
  await connectWithConfiguredAgent(page);

  const quality = page.getByLabel("Quality");
  await expect(quality.getByRole("option", { name: "High Quality" })).toHaveAttribute("value", "high");
  await expect(quality.getByRole("option", { name: "Driver custom quality" })).toHaveAttribute(
    "value",
    "custom",
  );
});

test("high-speed toggle is hidden when the driver does not report it", async ({ page }) => {
  await page.goto("/print-studio/");
  await fakeLoopback(page);
  await connectWithConfiguredAgent(page);

  await expect(page.getByRole("checkbox", { name: "High speed / bidirectional" })).toHaveCount(0);
  await expect(page.getByText(/high speed \/ bidirectional is unavailable.*driver default remains in effect/i))
    .toBeVisible();
});

test("color mode uses the driver default and carries the selected driver option", async ({ page }) => {
  const requests = await fakeLoopback(page, { colorModeCapabilities: true, previewDelayMs: 50 });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "color-mode.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });

  const colorMode = page.getByLabel("Color mode");
  await expect(colorMode).toBeVisible();
  await expect(colorMode).toHaveValue("");
  await expect(colorMode.getByRole("option", { name: /Driver default/ })).toHaveAttribute(
    "value",
    "",
  );
  await expect(colorMode.getByRole("option", { name: "Color", exact: true }))
    .toHaveAttribute("value", "driver-color");
  await expect(colorMode.getByRole("option", { name: "Black and white (Grayscale)", exact: true }))
    .toHaveAttribute("value", "driver-black-and-white");
  await expect(colorMode.getByRole("option", { name: "Black and white (Monochrome)", exact: true }))
    .toHaveAttribute("value", "driver-monochrome");

  const savedSettings = page.waitForResponse((response) =>
    response.request().method() === "PUT" &&
    new URL(response.url()).pathname.endsWith("/settings"),
  );
  await colorMode.selectOption("driver-black-and-white");
  expect((await savedSettings).status()).toBe(204);
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
  await page.getByRole("button", { name: "Print photos one per page" }).click();

  const previewSettings = requests
    .filter((request) => request.url.endsWith("/preview"))
    .map((request) => JSON.parse(request.body).settings);
  const jobSettings = JSON.parse(
    requests.find((request) => request.url === "/api/print/jobs")?.body ?? "{}",
  ).settings;
  expect(previewSettings.at(-1).colorModeId).toBe("driver-black-and-white");
  expect(jobSettings.colorModeId).toBe("driver-black-and-white");

  await page.reload();
  await expect(page.getByLabel("Color mode")).toHaveValue("driver-black-and-white");
});

test("stale saved color mode does not block connection and is cleared", async ({ page }) => {
  await page.goto("/print-studio/");
  const requests = await fakeLoopback(page, {
    contextualColorMode: true,
    initialColorModeId: "driver-black-and-white",
  });
  const savedSettings = page.waitForResponse((response) =>
    response.request().method() === "PUT" &&
    new URL(response.url()).pathname.endsWith("/settings"),
  );
  await connectWithConfiguredAgent(page);

  await expect(page.getByRole("alert")).toContainText("Color mode selection cleared");
  await expect(page.getByLabel("Color mode")).toHaveCount(0);
  expect((await savedSettings).status()).toBe(204);
  const recoverySettings = requests.find(
    (request) => request.url.endsWith("/settings") && request.method === "PUT",
  );
  expect(JSON.parse(recoverySettings?.body ?? "{}").colorModeId).toBeNull();
});

test("consecutive color-mode save failures restore the last persisted selection", async ({ page }) => {
  await page.goto("/print-studio/");
  await fakeLoopback(page, {
    colorModeCapabilities: true,
    failedSettingsSaves: [1, 2],
    settingsSaveDelayMs: 100,
  });
  await connectWithConfiguredAgent(page);

  const colorMode = page.getByLabel("Color mode");
  await colorMode.selectOption("driver-black-and-white");
  await colorMode.selectOption("driver-monochrome");

  await expect(colorMode).toHaveValue("");
  await expect(page.getByRole("alert")).toContainText("Could not save color mode setting.");
});

test("color-mode save failure restores the selected printer's persisted mode", async ({ page }) => {
  await page.goto("/print-studio/");
  await fakeLoopback(page, {
    colorModeCapabilities: true,
    secondPrinterColorModeId: "driver-black-and-white",
    failedSettingsSaves: [1],
  });
  await connectWithConfiguredAgent(page);
  await page.getByLabel("Printer").selectOption("Secondary Printer");

  const colorMode = page.getByLabel("Color mode");
  await expect(colorMode).toHaveValue("driver-black-and-white");
  await colorMode.selectOption("driver-color");

  await expect(colorMode).toHaveValue("driver-black-and-white");
  await expect(page.getByRole("alert")).toContainText("Could not save color mode setting.");
});

test("late color-mode save for another printer does not replace its rollback baseline", async ({ page }) => {
  await page.goto("/print-studio/");
  await fakeLoopback(page, {
    colorModeCapabilities: true,
    secondPrinterColorModeId: "driver-black-and-white",
    failedSettingsSaves: [2],
    firstSettingsSaveDelayMs: 300,
  });
  await connectWithConfiguredAgent(page);

  const firstSave = page.waitForResponse((response) =>
    response.request().method() === "PUT" &&
    new URL(response.url()).pathname.endsWith("/Synthetic%20Printer/settings"),
  );
  await page.getByLabel("Color mode").selectOption("driver-color");
  await page.getByLabel("Printer").selectOption("Secondary Printer");
  const colorMode = page.getByLabel("Color mode");
  await expect(colorMode).toHaveValue("driver-black-and-white");
  expect((await firstSave).status()).toBe(204);
  await colorMode.selectOption("driver-color");

  await expect(colorMode).toHaveValue("driver-black-and-white");
  await expect(page.getByRole("alert")).toContainText("Could not save color mode setting.");
});

test("color mode selector is hidden when the driver reports monochrome only", async ({ page }) => {
  await page.goto("/print-studio/");
  await fakeLoopback(page, { monochromeOnly: true });
  await connectWithConfiguredAgent(page);

  await expect(page.getByLabel("Color mode")).toHaveCount(0);
  await expect(page.getByText(/color mode is unavailable.*driver default remains in effect/i))
    .toBeVisible();
});

test("color-mode override is cleared when refreshed media capabilities omit both modes", async ({ page }) => {
  const requests = await fakeLoopback(page, {
    highSpeedCapabilities: true,
    contextualHighSpeed: true,
    colorModeCapabilities: true,
    contextualColorMode: true,
    previewDelayMs: 50,
  });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "contextual-color-mode.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });
  await page.getByLabel("Color mode").selectOption("driver-black-and-white");
  await page.getByRole("checkbox", { name: "High speed / bidirectional" }).check();
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();

  await page.getByLabel("Media type", { exact: true }).selectOption("glossy");
  await expect(page.getByRole("alert")).toContainText("Color mode selection cleared");
  await expect(page.getByRole("alert")).toContainText("High speed / bidirectional selection cleared");
  await expect(page.getByLabel("Color mode")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
  await page.getByRole("button", { name: "Print photos one per page" }).click();

  const jobSettings = JSON.parse(
    requests.find((request) => request.url === "/api/print/jobs")?.body ?? "{}",
  ).settings;
  expect(jobSettings.colorModeId).toBeNull();
});

test("high-speed toggle starts at the driver default and carries its override", async ({ page }) => {
  await page.goto("/print-studio/");
  const requests = await fakeLoopback(page, { highSpeedCapabilities: true, previewDelayMs: 100 });
  await connectWithConfiguredAgent(page);
  const toggle = page.getByRole("checkbox", { name: "High speed / bidirectional" });
  await expect(toggle).toBeVisible();
  await expect(toggle).not.toBeChecked();
  await expect(page.getByText(/enabling it may increase speed while reducing output quality/i))
    .toBeVisible();

  await choosePhotos(page, {
    name: "synthetic-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
  await toggle.check();
  await expect(page.getByText(/preview updating/i)).toBeVisible();
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
  await page.getByRole("button", { name: "Print photos one per page" }).click();

  const previewSettings = requests
    .filter((request) => request.url.endsWith("/preview"))
    .map((request) => JSON.parse(request.body).settings);
  const jobSettings = JSON.parse(
    requests.find((request) => request.url === "/api/print/jobs")?.body ?? "{}",
  ).settings;
  expect(previewSettings.at(-1).highSpeed).toBe(true);
  expect(jobSettings.highSpeed).toBe(true);
});

test("high-speed override clears when refreshed media capabilities omit the setting", async ({ page }) => {
  const requests = await fakeLoopback(page, {
    highSpeedCapabilities: true,
    contextualHighSpeed: true,
    previewDelayMs: 50,
  });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "contextual-high-speed.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });

  const toggle = page.getByRole("checkbox", { name: "High speed / bidirectional" });
  await toggle.check();
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
  await page.getByLabel("Media type", { exact: true }).selectOption("glossy");
  await expect(toggle).toHaveCount(0);
  await expect(page.getByRole("alert")).toContainText("High speed / bidirectional selection cleared");
  await expect.poll(() => requests.some((request) =>
    request.url.includes("/capabilities?") &&
    new URL(`http://localhost${request.url}`).searchParams.get("mediaTypeId") === "glossy",
  )).toBe(true);
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();

  const lastPreview = requests
    .filter((request) => request.url.endsWith("/preview"))
    .map((request) => JSON.parse(request.body).settings)
    .at(-1);
  expect(lastPreview.highSpeed).toBeNull();
});

test("borderless uses the reported expansion and clears it when the media changes", async ({ page }) => {
  const requests = await fakeLoopback(page, { borderlessCapabilities: true, previewDelayMs: 100 });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "borderless.jpg", mimeType: "image/jpeg", buffer: Buffer.from("borderless photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText("ready");

  const printButton = page.getByRole("button", { name: "Print photos one per page" });
  const borderless = page.getByRole("checkbox", { name: "Borderless", exact: true });
  await expect(borderless).toBeEnabled();
  await borderless.check();
  await expect(page.getByText(/Image extends 1\.25 mm past each paper edge/)).toBeVisible();
  await expect(page.getByText(/Preview updating/)).toBeVisible();
  await expect(printButton).toBeDisabled();
  await expect(printButton).toBeEnabled();

  await printButton.click();
  await expect(page.locator(".print-batch-status")).toHaveText("completed");
  const jobSettings = JSON.parse(requests.find((request) =>
    request.url === "/api/print/jobs" && request.method === "POST",
  )!.body).settings;
  expect(jobSettings).toMatchObject({
    borderless: true,
    borderlessExpansionId: "driver-expansion-middle",
    borderlessExpansionMm: 1.25,
    paperSizeId: "4x6",
    mediaTypeId: "matte",
  });

  await page.getByLabel("Media type", { exact: true }).selectOption("glossy");
  await expect(borderless).toBeDisabled();
  await expect(borderless).not.toBeChecked();
  await expect(page.getByRole("alert")).toContainText("Borderless selection cleared");
});

test("capability refresh enables media-specific borderless and clears it when unsupported", async ({ page }) => {
  const requests = await fakeLoopback(page, {
    contextualBorderless: true,
    previewDelayMs: 50,
  });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "contextual.jpg", mimeType: "image/jpeg", buffer: Buffer.from("contextual photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText("ready");

  const borderless = page.getByRole("checkbox", { name: "Borderless", exact: true });
  await expect(borderless).toBeDisabled();
  await page.getByLabel("Media type", { exact: true }).selectOption("glossy");
  await expect(borderless).toBeEnabled();
  await borderless.check();
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();

  await page.getByLabel("Media type", { exact: true }).selectOption("matte");
  await expect(borderless).toBeDisabled();
  await expect(borderless).not.toBeChecked();
  await expect(page.getByRole("alert")).toContainText("Borderless selection cleared");
  const printButton = page.getByRole("button", { name: "Print photos one per page" });
  await expect(printButton).toBeEnabled();
  await printButton.click();
  await expect(page.locator(".print-batch-status")).toHaveText("completed");

  const capabilityContexts = requests
    .filter((request) => request.url.includes("/capabilities"))
    .map((request) => new URL(`http://localhost${request.url}`).searchParams);
  expect(capabilityContexts.some((query) =>
    query.get("paperSizeId") === "4x6" && query.get("mediaTypeId") === "glossy",
  )).toBe(true);
  const printSettings = JSON.parse(requests.find((request) =>
    request.url === "/api/print/jobs" && request.method === "POST",
  )!.body).settings;
  expect(printSettings.borderless).toBe(false);
  expect(printSettings.borderlessExpansionId).toBeNull();
  expect(printSettings.borderlessExpansionMm).toBeNull();
});

test("selecting a preset refreshes capabilities for its paper and media context", async ({ page }) => {
  const requests = await fakeLoopback(page, {
    contextualBorderless: true,
    contextualPreset: true,
  });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);

  await page.getByLabel("Saved preset").selectOption("glossy-preset");
  await expect(page.getByRole("checkbox", { name: "Borderless", exact: true })).toBeEnabled();
  expect(requests.some((request) =>
    request.url.includes("/capabilities?paperSizeId=4x6&mediaTypeId=glossy"),
  )).toBe(true);
});

test("crop state is independent per photo and the preview crop is submitted", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready", "ready"]);

  await page.getByRole("button", { name: "Crop in" }).click();
  const rows = page.locator(".print-batch li");
  await rows.nth(1).locator(".print-batch-photo").click();
  await page.getByRole("button", { name: "Crop in" }).click();
  await page.getByRole("button", { name: "Move crop right" }).click();
  await rows.nth(0).locator(".print-batch-photo").click();
  await expect(page.getByText(/width 1080\.0/)).toBeVisible();
  const previewCrops = Object.fromEntries(requests
    .filter((request) => request.url.endsWith("/preview"))
    .map((request) => [
      request.url.split("/")[3],
      JSON.parse(request.body).crop,
    ]));
  expect(previewCrops["synthetic-image-1"]).toEqual({ x: 60, y: 90, width: 1080, height: 1620 });
  expect(previewCrops["synthetic-image-2"]).toEqual({ x: 80, y: 90, width: 1080, height: 1620 });

  await page.getByRole("button", { name: "Print photos one per page" }).click();
  await expect(page.locator(".print-batch-status")).toHaveText(["completed", "completed"]);
  const submittedCrops = requests
    .filter((request) => request.url === "/api/print/jobs" && request.method === "POST")
    .map((request) => JSON.parse(request.body).crop);
  expect(submittedCrops).toEqual([
    previewCrops["synthetic-image-1"],
    previewCrops["synthetic-image-2"],
  ]);
});

test("aspect ratio locks remain independent per photo and custom crops stay contained", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready", "ready"]);

  const rows = page.locator(".print-batch li");
  const ratio = page.getByLabel("Crop aspect ratio");
  await expect(ratio).toHaveValue("original");
  await ratio.selectOption("1:1");
  await expect(page.getByText(/width 1200\.0, height 1200\.0/)).toBeVisible();
  await ratio.selectOption("custom");
  await page.getByLabel("Custom ratio").fill("1.7778");
  await expect.poll(async () => {
    const text = await page.locator(".print-crop-controls p").textContent();
    const width = Number(text?.match(/width ([\d.]+)/)?.[1]);
    const height = Number(text?.match(/height ([\d.]+)/)?.[1]);
    return width / height;
  }).toBeCloseTo(1.7778, 3);

  await rows.nth(1).locator(".print-batch-photo").click();
  await expect(ratio).toHaveValue("original");
  await ratio.selectOption("5:7");
  await rows.nth(0).locator(".print-batch-photo").click();
  await expect(ratio).toHaveValue("custom");

  const previewRequests = requests.filter((request) => request.url.endsWith("/preview"));
  const latest = JSON.parse(previewRequests.at(-1)?.body ?? "{}");
  expect(latest.cropAspectRatio).toBeCloseTo(1.7778, 3);
  expect(latest.crop.x).toBeGreaterThanOrEqual(0);
  expect(latest.crop.y).toBeGreaterThanOrEqual(0);
  expect(latest.crop.x + latest.crop.width).toBeLessThanOrEqual(1200);
  expect(latest.crop.y + latest.crop.height).toBeLessThanOrEqual(1800);
});

test("N-up uses an explicit existing size and submits the ordered preview crops across pages", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready", "ready"]);
  const rows = page.locator(".print-batch li");
  await page.getByRole("button", { name: "Crop in" }).click();
  await rows.nth(1).locator(".print-batch-photo").click();
  await page.getByRole("button", { name: "Crop in" }).click();
  await page.getByRole("button", { name: "Move crop right" }).click();
  await page.getByLabel("Output layout").selectOption("n-up");
  await expect(page.getByRole("button", { name: "Print N-up sheet" })).toBeDisabled();
  await page.getByLabel("Photo size on sheet").selectOption("35x45");
  await page.getByLabel("Photos per page").fill("1");
  await expect(page.getByRole("button", { name: "Print N-up sheet" })).toBeEnabled();
  await expect(page.getByRole("navigation", { name: "N-up preview pages" })).toContainText("Page 1 of 2");
  await expect(page.getByText(/2 page\(s\)/)).toBeVisible();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(page.locator(".print-paper img")).toHaveAttribute("alt", "N-up print preview, page 2");

  const previewRequest = requests
    .filter((request) => request.url.endsWith("/preview") && JSON.parse(request.body).sheet)
    .at(-1)!;
  const previewPayload = JSON.parse(previewRequest.body);
  expect(previewPayload.sheet).toEqual({ photoSizeId: "35x45", photosPerPage: 1 });
  expect(previewPayload.photos.map((photo: { imageId: string }) => photo.imageId))
    .toEqual(["synthetic-image-1", "synthetic-image-2"]);
  expect(previewPayload.photos.map((photo: { crop: unknown }) => photo.crop))
    .toEqual([
      { x: 60, y: 90, width: 1080, height: 1620 },
      { x: 80, y: 90, width: 1080, height: 1620 },
    ]);

  await page.getByRole("button", { name: "Print N-up sheet" }).click();
  await expect(page.locator(".print-batch-status")).toHaveText(["completed", "completed"]);
  const jobPayload = JSON.parse(requests.find((request) =>
    request.url === "/api/print/jobs" && request.method === "POST",
  )!.body);
  expect(jobPayload.sheet).toEqual(previewPayload.sheet);
  expect(jobPayload.photos).toEqual(previewPayload.photos);
});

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

test("Print Studio starts disconnected without opening a photo or making API requests", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await expect(page.getByRole("status")).toContainText(/not connected|disconnected/i);
  await expect(page.getByRole("button", { name: "Connect" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Print photo" })).toBeDisabled();
  expect(requests).toEqual([]);
});

test("configured loopback URL and token connect directly without opening a photo or queuing a job", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);

  expect(requests.some((request) => request.url === "/api/images")).toBe(false);
  expect(requests.some((request) => request.url.startsWith("/api/print/jobs"))).toBe(false);
  expect(requests.every((request) => request.headers.authorization === `Bearer ${TOKEN}`)).toBe(true);
  expect(requests.some((request) => request.url.includes("/api/session/"))).toBe(false);
  await expect(page.getByRole("button", { name: "Disconnect" })).toBeVisible();
  await expect(page.locator("body")).not.toContainText(TOKEN);
  expect(await page.evaluate(() => JSON.parse(sessionStorage.getItem("photomaster.printAgentConnection.v1")!)))
    .toEqual({ apiBaseUrl: API, connectionToken: TOKEN });
});

test("same-tab refresh reconnects from session storage and Disconnect clears it", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  const firstConnectionCalls = requests.length;

  await page.reload();
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
  expect(requests.length).toBeGreaterThan(firstConnectionCalls);
  expect(requests.slice(firstConnectionCalls).every((request) =>
    request.headers.authorization === `Bearer ${TOKEN}`)).toBe(true);

  const requestCount = requests.length;
  await page.getByRole("button", { name: "Disconnect" }).click();
  await expect(page.getByRole("status")).toContainText("The saved URL and token were cleared");
  expect(await page.evaluate(() => sessionStorage.getItem("photomaster.printAgentConnection.v1"))).toBeNull();
  expect(requests).toHaveLength(requestCount);

  await page.reload();
  await expect(page.getByRole("button", { name: "Connect" })).toBeVisible();
  expect(requests).toHaveLength(requestCount);
});

test("a failed connection keeps the saved details available for retry", async ({ page }) => {
  const requests = await fakeLoopback(page, { failRequests: 1 });
  await page.goto("/print-studio/");
  await page.getByLabel("Print Agent API URL").fill(API);
  await page.getByLabel("Connection token").fill(TOKEN);
  await page.getByRole("button", { name: "Connect" }).click();
  await expect(page.getByRole("status")).toContainText("AGENT_BUSY");
  await expect(page.getByLabel("Print Agent API URL")).toHaveValue(API);
  await expect(page.getByLabel("Connection token")).toHaveValue(TOKEN);
  await expect(page.getByRole("button", { name: "Retry connection" })).toBeVisible();
  await expect(page.getByRole("status")).not.toContainText(TOKEN);
  expect(await page.evaluate(() => sessionStorage.getItem("photomaster.printAgentConnection.v1")))
    .toContain(TOKEN);

  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
  expect(requests.length).toBeGreaterThan(1);
});

test("malformed saved state is visible and makes no connection request", async ({ page }) => {
  await page.addInitScript((key) => sessionStorage.setItem(key, "{bad json"), STORAGE_KEY);
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await expect(page.getByRole("status")).toContainText("SAVED_CONNECTION_INVALID");
  await expect(page.getByRole("button", { name: "Connect" })).toBeVisible();
  expect(requests).toEqual([]);
});

test("unavailable session storage shows an error instead of claiming refresh persistence", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, "sessionStorage", {
      configurable: true,
      get() {
        throw new DOMException("Storage denied", "SecurityError");
      },
    });
  });
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await expect(page.getByRole("status")).toContainText("STORAGE_UNAVAILABLE");
  await page.getByLabel("Print Agent API URL").fill(API);
  await page.getByLabel("Connection token").fill(TOKEN);
  await page.getByRole("button", { name: "Retry connection" }).click();
  await expect(page.getByRole("status")).toContainText("STORAGE_UNAVAILABLE");
  expect(requests).toEqual([]);
});

test("connection form is keyboard usable and fits a mobile viewport", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/print-studio/");
  await page.getByLabel("Print Agent API URL").fill(API);
  const tokenInput = page.getByLabel("Connection token");
  await tokenInput.fill(TOKEN);
  await tokenInput.press("Enter");
  await expect(page.getByRole("status")).toContainText("Connected to the local Print Agent");
  const viewport = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
  }));
  expect(viewport.scrollWidth).toBeLessThanOrEqual(viewport.width);
  expect(requests.length).toBeGreaterThan(0);
});

test("clicking the skip link preserves its in-page anchor and connection status", async ({ page }) => {
  await page.goto("/print-studio/");
  const status = page.getByRole("status");
  const initialStatus = await status.innerText();

  await page.keyboard.press("Tab");
  await expect(page.locator(".skip-link")).toBeFocused();
  await page.locator(".skip-link").click();

  await expect.poll(() => page.evaluate(() => window.location.hash)).toBe("#main");
  await expect(status).toHaveText(initialStatus);
});

test("print readiness requires a current preview and supported settings", async ({ page }) => {
  const requests = await fakeLoopback(page, { previewDelayMs: 250 });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  const printButton = page.getByRole("button", { name: "Print photos one per page" });
  await expect(printButton).toBeDisabled();
  const uploadRequestPromise = page.waitForRequest((request) =>
    new URL(request.url()).pathname === "/api/images"
  );
  await choosePhotos(page, {
    name: "synthetic-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });
  const uploadRequest = await uploadRequestPromise;
  expect(uploadRequest.method()).toBe("POST");
  expect(uploadRequest.headers()["x-photo-filename"]).toBe("synthetic-photo.jpg");
  await expect(page.getByText("synthetic-photo.svg")).toBeVisible();
  await expect(page.getByText(/preview updating/i)).toBeVisible();
  await expect(printButton).toBeDisabled();
  await expect(page.getByRole("img", { name: /print preview/i })).toBeVisible();
  const initialPreviewPayload = JSON.parse(
    requests.find((request) => request.url.endsWith("/preview"))?.body ?? "{}",
  );
  expect(initialPreviewPayload).toEqual({
    settings: expect.objectContaining({ fitMode: "fit", paperSizeId: "4x6" }),
    softProof: true,
    crop: { x: 0, y: 0, width: 1200, height: 1800 },
    cropAspectRatio: 1200 / 1800,
  });
  await expect(page.getByText(/below the 240 PPI guideline/i)).toBeVisible();
  await expect(page.getByRole("checkbox", { name: /borderless/i })).toBeDisabled();
  await expect(printButton).toBeEnabled();

  await page.getByLabel("Fit mode").selectOption("fill");
  await expect(page.getByText(/preview updating/i)).toBeVisible();
  await expect(printButton).toBeDisabled();
  await expect(printButton).toBeEnabled();
  const softProofOffRequest = page.waitForRequest((request) => {
    if (!new URL(request.url()).pathname.endsWith("/preview")) return false;
    return JSON.parse(request.postData() ?? "{}").softProof === false;
  });
  await page.getByRole("checkbox", { name: /soft proof/i }).uncheck();
  await softProofOffRequest;
  await expect(printButton).toBeDisabled();
  await expect(printButton).toBeEnabled();

  const previewPayloads = requests
    .filter((request) => request.url.endsWith("/preview"))
    .map((request) => JSON.parse(request.body));
  expect(previewPayloads).toHaveLength(3);
  expect(previewPayloads[1]).toEqual({
    settings: expect.objectContaining({ fitMode: "fill", paperSizeId: "4x6" }),
    softProof: true,
    crop: { x: 0, y: 0, width: 1200, height: 1800 },
    cropAspectRatio: 1200 / 1800,
  });
  expect(previewPayloads[2]).toEqual({
    settings: expect.objectContaining({ fitMode: "fill", paperSizeId: "4x6" }),
    softProof: false,
    crop: { x: 0, y: 0, width: 1200, height: 1800 },
    cropAspectRatio: 1200 / 1800,
  });
});

test("linked margins update the preview and unknown printer hard margins are warned", async ({ page }) => {
  await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "margin-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });
  await expect(page.locator(".print-batch-status")).toHaveText(["ready"]);
  await expect(page.getByLabel("Printer hard margins")).toHaveText("Printer hard margins are unknown.");
  await expect(page.getByText(
    "Printer hard margins are unknown; content near the paper edge may be clipped.",
  )).toBeVisible();

  const linkedPreview = page.waitForRequest((request) =>
    new URL(request.url()).pathname.endsWith("/preview") &&
    JSON.parse(request.postData() ?? "{}").settings.margins?.topMm === 4
  );
  await page.getByLabel("Top margin (mm)").fill("4");
  await linkedPreview;
  await expect(page.getByLabel("Right margin (mm)")).toHaveValue("4");
  await expect(page.getByLabel("Bottom margin (mm)")).toHaveValue("4");
  await expect(page.getByLabel("Left margin (mm)")).toHaveValue("4");

  await page.getByLabel("Link all margins").uncheck();
  const independentPreview = page.waitForRequest((request) => {
    if (!new URL(request.url()).pathname.endsWith("/preview")) return false;
    const margins = JSON.parse(request.postData() ?? "{}").settings.margins;
    return margins?.rightMm === 7 && margins?.topMm === 4;
  });
  await page.getByLabel("Right margin (mm)").fill("7");
  await independentPreview;
  await expect(page.getByLabel("Top margin (mm)")).toHaveValue("4");
  await expect(page.getByLabel("Right margin (mm)")).toHaveValue("7");

  const relinkedPreview = page.waitForRequest((request) => {
    if (!new URL(request.url()).pathname.endsWith("/preview")) return false;
    const margins = JSON.parse(request.postData() ?? "{}").settings.margins;
    return margins?.topMm === 4 && margins?.rightMm === 4;
  });
  await page.getByLabel("Link all margins").check();
  await relinkedPreview;
  await expect(page.getByLabel("Right margin (mm)")).toHaveValue("4");
});

test("a failed preview after selecting another photo cannot reuse the previous preview", async ({ page }) => {
  const requests = await fakeLoopback(page, { failedPreviewImageId: "synthetic-image-2" });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready", "ready"]);

  const printButton = page.getByRole("button", { name: "Print photos one per page" });
  await expect(printButton).toBeEnabled();
  await page.locator(".print-batch li").nth(1).locator(".print-batch-photo").click();
  await expect(page.getByRole("alert")).toContainText("Synthetic preview failure.");
  await expect(printButton).toBeDisabled();
  expect(requests.some((request) =>
    request.url === "/api/images/synthetic-image-2/preview",
  )).toBe(true);
});

test("paper orientation updates the preview and dimensions sent to print", async ({ page }) => {
  const requests = await fakeLoopback(page);
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);

  await choosePhotos(page, {
    name: "synthetic-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });
  await expect(page.getByRole("img", { name: /print preview/i })).toBeVisible();

  const orientation = page.getByLabel("Paper orientation");
  await expect(orientation).toHaveValue("portrait");
  await expect(page.getByLabel("Width (mm)")).toHaveValue("101.6");
  await expect(page.getByLabel("Height (mm)")).toHaveValue("152.4");

  await orientation.selectOption("landscape");
  await expect(page.getByLabel("Width (mm)")).toHaveValue("152.4");
  await expect(page.getByLabel("Height (mm)")).toHaveValue("101.6");
  await expect(orientation).toHaveValue("landscape");
  await expect.poll(() => requests.filter((request) => request.url.endsWith("/preview")).length)
    .toBe(2);
  await expect(page.getByRole("img", { name: /print preview/i })).toBeVisible();

  const previewSettings = JSON.parse(
    requests.filter((request) => request.url.endsWith("/preview")).at(-1)?.body ?? "{}",
  ).settings;
  expect(previewSettings).toMatchObject({
    widthMm: 152.4,
    heightMm: 101.6,
  });
  const paperRatio = await page.locator(".print-paper").evaluate((paper) => {
    const bounds = paper.getBoundingClientRect();
    return bounds.width / bounds.height;
  });
  expect(paperRatio).toBeCloseTo(1.5, 1);

  const printRequestPromise = page.waitForRequest((request) =>
    new URL(request.url()).pathname === "/api/print/jobs" && request.method() === "POST"
  );
  await page.getByRole("button", { name: "Print photos one per page" }).click();
  const printRequest = await printRequestPromise;
  expect(JSON.parse(printRequest.postData() ?? "{}").settings).toMatchObject({
    widthMm: 152.4,
    heightMm: 101.6,
  });
});

test("Auto orientation follows the selected photo and is sent with the print job", async ({ page }) => {
  const requests = await fakeLoopback(page, { landscapePhoto: true });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "landscape-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic landscape image"),
  });
  await expect(page.getByRole("img", { name: /print preview/i })).toBeVisible();

  const orientation = page.getByLabel("Paper orientation");
  await orientation.selectOption("auto");
  await expect(orientation).toHaveValue("auto");
  await expect.poll(() => requests.filter((request) => request.url.endsWith("/preview")).length)
    .toBe(2);
  await expect.poll(async () => page.locator(".print-paper").evaluate((paper) => {
    const bounds = paper.getBoundingClientRect();
    return bounds.width / bounds.height;
  })).toBeGreaterThan(1);

  const printRequestPromise = page.waitForRequest((request) =>
    new URL(request.url()).pathname === "/api/print/jobs" && request.method() === "POST"
  );
  await page.getByRole("button", { name: "Print photos one per page" }).click();
  const printRequest = await printRequestPromise;
  expect(JSON.parse(printRequest.postData() ?? "{}").settings.orientationMode).toBe("auto");
});

test("copy count is visible in the preview and sent with the print job", async ({ page }) => {
  const requests = await fakeLoopback(page, { previewDelayMs: 250 });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "copies-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });

  const copies = page.getByLabel("Copies", { exact: true });
  const previewCopies = page.getByLabel("Preview copy count");
  await expect(copies).toHaveValue("1");
  await expect(previewCopies).toHaveText("1 copy");

  await copies.fill("3");
  await expect(page.getByText(/preview updating/i)).toBeVisible();
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeDisabled();
  await expect(previewCopies).toHaveText("3 copies");

  const printRequestPromise = page.waitForRequest((request) =>
    new URL(request.url()).pathname === "/api/print/jobs" && request.method() === "POST"
  );
  await page.getByRole("button", { name: "Print photos one per page" }).click();
  const printRequest = await printRequestPromise;
  expect(JSON.parse(printRequest.postData() ?? "{}").settings.copies).toBe(3);
  expect(requests.some((request) => request.url.endsWith("/preview"))).toBe(true);
});

test("PhotoMaster queue exposes confirmed pause, resume, cancel, and refresh actions", async ({ page }) => {
  const requests = await fakeLoopback(page, { pendingJobs: true, holdJobs: true });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, {
    name: "queue-photo.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from("synthetic image bytes"),
  });
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeEnabled();
  await page.getByRole("button", { name: "Print photos one per page" }).click();

  const queue = page.locator(".print-recent-jobs").filter({ hasText: "PhotoMaster print queue" });
  await expect(queue).toContainText("synthetic-photo.svg");
  await page.getByRole("button", { name: "Pause", exact: true }).click();
  await expect(queue).toContainText("paused");
  await page.getByRole("button", { name: "Resume", exact: true }).click();
  await expect(queue).toContainText("printing");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(queue).toContainText("cancelled");
  await page.getByRole("button", { name: "Refresh queue" }).click();

  expect(requests.some((request) => request.url === "/api/print/queue" && request.method === "GET")).toBe(true);
  expect(requests.some((request) => request.url.endsWith("/pause") && request.method === "POST")).toBe(true);
  expect(requests.some((request) => request.url.endsWith("/resume") && request.method === "POST")).toBe(true);
  expect(requests.some((request) => request.url.endsWith("/cancel") && request.method === "POST")).toBe(true);
});

test("upload failure pauses later selected photos until Continue uploads them", async ({ page }) => {
  const requests = await fakeLoopback(page, { failedUploads: ["first.jpg"] });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
    { name: "third.jpg", mimeType: "image/jpeg", buffer: Buffer.from("third photo") },
  ]);
  const rows = page.locator(".print-batch li");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0).locator(".print-batch-status")).toHaveText("failed");
  await expect(rows.nth(1).locator(".print-batch-status")).toHaveText("pending");
  await expect(rows.nth(2).locator(".print-batch-status")).toHaveText("pending");
  const uploads = () => requests
    .filter((request) => request.url === "/api/images" && request.method === "POST")
    .map((request) => request.headers["x-photo-filename"]);
  expect(uploads()).toEqual(["first.jpg"]);

  await page.getByRole("button", { name: "Continue uploads" }).click();
  await expect(page.locator(".print-batch-status")).toHaveText(["failed", "ready", "ready"]);
  expect(uploads()).toEqual(["first.jpg", "second.jpg", "third.jpg"]);
});

test("Stop after upload failure leaves later selected photos pending", async ({ page }) => {
  const requests = await fakeLoopback(page, { failedUploads: ["first.jpg"] });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "first.jpg", mimeType: "image/jpeg", buffer: Buffer.from("first photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
    { name: "third.jpg", mimeType: "image/jpeg", buffer: Buffer.from("third photo") },
  ]);
  const rows = page.locator(".print-batch li");
  await expect(rows.nth(0).locator(".print-batch-status")).toHaveText("failed");
  await expect(page.getByRole("button", { name: "Stop remaining uploads" })).toBeVisible();
  await page.getByRole("button", { name: "Stop remaining uploads" }).click();
  await expect(page.locator(".print-batch-status")).toHaveText(["failed", "pending", "pending"]);
  expect(requests.filter((request) => request.url === "/api/images" && request.method === "POST"))
    .toHaveLength(1);
});

test("batch selection preserves order, isolates upload errors, and supports remove, reorder, and retry", async ({ page }) => {
  await fakeLoopback(page, { failedUploads: ["bad.jpg"] });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "bad.jpg", mimeType: "image/jpeg", buffer: Buffer.from("invalid photo") },
    { name: "second.jpg", mimeType: "image/jpeg", buffer: Buffer.from("second photo") },
    { name: "third.jpg", mimeType: "image/jpeg", buffer: Buffer.from("third photo") },
  ]);
  const rows = page.locator(".print-batch li");
  await expect(rows).toHaveCount(3);
  await expect(rows.nth(0)).toContainText("bad.jpg");
  await expect(rows.nth(0)).toContainText("Synthetic invalid image.");
  await expect(rows.nth(1)).toContainText("second.jpg");
  await expect(rows.nth(2)).toContainText("third.jpg");

  await page.getByRole("button", { name: "Move third.jpg up" }).click();
  await expect(rows.nth(1)).toContainText("third.jpg");
  await page.getByRole("button", { name: "Remove second.jpg" }).click();
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText("bad.jpg");

  await expect(page.getByRole("button", { name: "Retry bad.jpg" })).toBeEnabled();
  await page.getByRole("button", { name: "Retry bad.jpg" }).click();
  await expect(rows.nth(0).locator(".print-batch-status")).toHaveText("ready");
});

test("a failed batch item can continue with later photos in order and serially", async ({ page }) => {
  const requests = await fakeLoopback(page, { failedJobs: [1], pendingJobs: true });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await uploadBatch(page);
  await page.getByRole("button", { name: "Print photos one per page" }).click();
  await expect(page.getByRole("button", { name: "Continue remaining photos" })).toBeVisible();
  await page.getByRole("button", { name: "Continue remaining photos" }).click();
  await expect(page.locator(".print-batch-status")).toHaveText(["failed", "completed"]);

  const jobPosts = requests.filter((request) => request.url === "/api/print/jobs" && request.method === "POST");
  expect(jobPosts.map((request) => JSON.parse(request.body).imageId)).toEqual([
    "synthetic-image-1",
    "synthetic-image-2",
  ]);
  const firstJobFinished = requests.findIndex((request) => request.url === "/api/print/jobs/synthetic-job-1");
  const secondJobStarted = requests.findIndex((request) =>
    request.url === "/api/print/jobs" &&
    request.method === "POST" &&
    JSON.parse(request.body).imageId === "synthetic-image-2"
  );
  expect(firstJobFinished).toBeGreaterThan(-1);
  expect(secondJobStarted).toBeGreaterThan(firstJobFinished);
});

test("a failed batch item can stop the remaining photos", async ({ page }) => {
  const requests = await fakeLoopback(page, { failedJobs: [1], pendingJobs: true });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await uploadBatch(page);
  await page.getByRole("button", { name: "Print photos one per page" }).click();
  await expect(page.getByRole("button", { name: "Stop remaining photos" })).toBeVisible();
  await page.getByRole("button", { name: "Stop remaining photos" }).click();
  await expect(page.locator(".print-batch-status")).toHaveText(["failed", "ready"]);
  expect(requests.filter((request) => request.url === "/api/print/jobs" && request.method === "POST"))
    .toHaveLength(1);
});

test("an unknown print result stays indeterminate and is not offered for retry", async ({ page }) => {
  await fakeLoopback(page, { unknownJobs: [1] });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "uncertain.jpg", mimeType: "image/jpeg", buffer: Buffer.from("synthetic photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready"]);

  await page.getByRole("button", { name: "Print photos one per page" }).click();

  await expect(page.locator(".print-batch-status")).toHaveText(["unknown"]);
  await expect(page.getByRole("button", { name: "Retry uncertain.jpg" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Print photos one per page" })).toBeDisabled();
});

test("an N-up job with an unknown result cannot be retried as a failed sheet", async ({ page }) => {
  await fakeLoopback(page, { unknownJobs: [1] });
  await page.goto("/print-studio/");
  await connectWithConfiguredAgent(page);
  await choosePhotos(page, [
    { name: "uncertain.jpg", mimeType: "image/jpeg", buffer: Buffer.from("synthetic photo") },
  ]);
  await expect(page.locator(".print-batch-status")).toHaveText(["ready"]);
  await page.getByLabel("Output layout").selectOption("n-up");
  await page.getByLabel("Photo size on sheet").selectOption("35x45");
  await expect(page.getByRole("button", { name: "Print N-up sheet" })).toBeEnabled();

  await page.getByRole("button", { name: "Print N-up sheet" }).click();

  await expect(page.locator(".print-batch-status")).toHaveText(["unknown"]);
  await expect(page.getByRole("button", { name: "Retry N-up sheet" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Print N-up sheet" })).toBeDisabled();
});

test("Print Studio remains readable in dark mode at desktop and mobile widths", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/print-studio/");
  await page.locator(".icon-button").click();
  await expect.poll(() => page.locator("html").getAttribute("data-theme")).toBe("dark");

  const mobile = await page.evaluate(() => ({
    width: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    background: getComputedStyle(document.documentElement).backgroundColor,
  }));
  expect(mobile.scrollWidth).toBeLessThanOrEqual(mobile.width);
  expect(mobile.background).not.toBe("rgba(0, 0, 0, 0)");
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
