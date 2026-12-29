import assert from "node:assert/strict";
import { test } from "node:test";
import { createPrintApi, PrintApiError } from "../../src/ui/print/api.js";
import type {
  ImageMetadata,
  PrintJob,
  PrintSettings,
} from "../../src/ui/print/types.js";
import type { PrintAgentSession } from "../../src/ui/print/agent.js";

const session: PrintAgentSession = {
  apiBaseUrl: "http://127.0.0.1:43123",
  sessionToken: "test-session-token",
  expiresAt: "2030-01-01T00:00:00.000Z",
};

const settings: PrintSettings = {
  printerName: "Photo Printer",
  paperSizeId: "4x6",
  widthMm: 101.6,
  heightMm: 152.4,
  fitMode: "fit",
  mediaTypeId: "glossy",
  qualityId: "high",
  borderless: true,
  profileId: null,
  renderingIntent: "perceptual",
  colorOwner: "driver",
};

const metadata: ImageMetadata = {
  id: "image-1",
  fileName: "portrait.jpg",
  widthPx: 1200,
  heightPx: 1800,
  colorMode: "RGB",
  bitDepth: 8,
  embeddedProfileName: null,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

test("adds the session header to protected requests", async () => {
  const job: PrintJob = {
    id: "job/1",
    status: "queued",
    progressPercent: 0,
    canCancel: true,
  };
  const profile = {
    id: "profile-1",
    name: "Paper profile",
    printerName: null,
    paperName: null,
  };
  const replies = [
    jsonResponse({ id: "image-1" }),
    jsonResponse(metadata),
    jsonResponse(metadata),
    jsonResponse({
      previewDataUrl: "data:image/jpeg;base64,AA==",
      ppi: 300,
      gamutWarnings: [],
      warnings: [],
      settingsRevision: "revision-1",
    }),
    jsonResponse([{ name: "Photo Printer", isDefault: true }]),
    jsonResponse({
      paperSizes: [{ id: "4x6", label: "4 × 6 in" }],
      mediaTypes: [{ id: "glossy", label: "Glossy" }],
      qualityLevels: [{ id: "high", label: "High" }],
      supportsBorderless: true,
      colorOwners: ["driver"],
    }),
    jsonResponse(settings),
    new Response(null, { status: 204 }),
    jsonResponse([profile]),
    jsonResponse(profile),
    jsonResponse(job),
    jsonResponse(job),
    jsonResponse({ ...job, status: "cancelled" }),
    jsonResponse([{ id: "preset-1", name: "4 × 6", settings }]),
    jsonResponse([{
      timestamp: "2030-01-01T00:00:00.000Z",
      imageFileName: "portrait.jpg",
      printerName: "Photo Printer",
      paperName: "4 × 6",
      profileName: null,
      jobStatus: "completed",
    }]),
  ];
  const requests: Array<{ url: string; init?: RequestInit }> = [];
  const fetchImpl: typeof fetch = async (input, init) => {
    requests.push({ url: String(input), init });
    const reply = replies.shift();
    assert.ok(reply, "every API request has a configured local response");
    return reply;
  };
  const api = createPrintApi(session, fetchImpl);
  const profileFile = new File(["local ICC profile"], "paper.icc");

  assert.deepEqual(await api.openImage(), metadata);
  assert.deepEqual(await api.getImageMetadata("image/1"), metadata);
  await api.renderPreview("image-1", settings);
  await api.listPrinters();
  await api.getPrinterCapabilities("Photo Printer");
  await api.getPrinterSettings("Photo Printer");
  await api.savePrinterSettings("Photo Printer", settings);
  await api.listProfiles();
  await api.importProfile(profileFile);
  await api.createPrintJob("image-1", settings);
  await api.getPrintJob("job/1");
  await api.cancelPrintJob("job/1");
  await api.listPresets();
  await api.listPrintLogs();

  assert.deepEqual(
    requests.map(({ url }) => url),
    [
      `${session.apiBaseUrl}/api/dialogs/open-image`,
      `${session.apiBaseUrl}/api/images/image-1`,
      `${session.apiBaseUrl}/api/images/image%2F1`,
      `${session.apiBaseUrl}/api/images/image-1/preview`,
      `${session.apiBaseUrl}/api/printers`,
      `${session.apiBaseUrl}/api/printers/Photo%20Printer/capabilities`,
      `${session.apiBaseUrl}/api/printers/Photo%20Printer/settings`,
      `${session.apiBaseUrl}/api/printers/Photo%20Printer/settings`,
      `${session.apiBaseUrl}/api/profiles`,
      `${session.apiBaseUrl}/api/profiles`,
      `${session.apiBaseUrl}/api/print/jobs`,
      `${session.apiBaseUrl}/api/print/jobs/job%2F1`,
      `${session.apiBaseUrl}/api/print/jobs/job%2F1/cancel`,
      `${session.apiBaseUrl}/api/presets`,
      `${session.apiBaseUrl}/api/logs/prints`,
    ],
  );
  assert.equal(replies.length, 0);
  for (const { url, init } of requests) {
    assert.equal(new URL(url).origin, session.apiBaseUrl);
    assert.equal(new Headers(init?.headers).get("X-Session-Token"), session.sessionToken);
    assert.equal(init?.credentials, "omit");
  }
  assert.equal(requests[0]?.init?.body, undefined, "image selection sends no image bytes");
  assert.ok(requests[9]?.init?.body instanceof FormData, "profile import stays a local form upload");
  assert.equal(requests[10]?.init?.body instanceof File, false);
  assert.equal(requests[14]?.init?.method, "GET", "print logs are read from the local API");
});

test("reports API and local-network failures as recoverable errors", async () => {
  const api = createPrintApi(session, async () => jsonResponse({
    error: { code: "AGENT_BUSY", message: "The Print Agent is busy." },
  }, 503));
  await assert.rejects(api.listPrinters(), (error: unknown) => {
    assert.ok(error instanceof PrintApiError);
    assert.equal(error.status, 503);
    assert.equal(error.recoverable, true);
    assert.equal(error.message, "The Print Agent is busy.");
    return true;
  });

  const unavailableApi = createPrintApi(session, async () => {
    throw new TypeError("Failed to fetch");
  });
  await assert.rejects(unavailableApi.listPrinters(), (error: unknown) => {
    assert.ok(error instanceof PrintApiError);
    assert.equal(error.status, null);
    assert.equal(error.recoverable, true);
    return true;
  });

  const cancelledApi = createPrintApi(session, async () => {
    throw new DOMException("Request aborted", "AbortError");
  });
  await assert.rejects(
    cancelledApi.listPrinters(),
    { name: "AbortError" },
  );
  const dialogCancelledApi = createPrintApi(session, async () => new Response(null, {
    status: 204,
  }));
  assert.equal(await dialogCancelledApi.openImage(), null);
});

test("preserves unsupported-capability and driver-fallback warnings", async () => {
  const body = {
    error: {
      code: "CAPABILITY_UNAVAILABLE",
      message: "Printer capabilities could not be read.",
      warnings: ["Driver defaults are being used."],
    },
  };
  const api = createPrintApi(session, async () => jsonResponse(body, 422));
  await assert.rejects(api.getPrinterCapabilities("Photo Printer"), (error: unknown) => {
    assert.ok(error instanceof PrintApiError);
    assert.deepEqual(error.responseBody, body);
    assert.deepEqual(error.warnings, ["Driver defaults are being used."]);
    assert.equal(error.status, 422);
    return true;
  });
});
