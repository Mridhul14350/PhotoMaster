import assert from "node:assert/strict";
import { test } from "node:test";
import { createPrintApi, PrintApiError } from "../../src/ui/print/api.js";
import type {
  ImageMetadata,
  PrintJob,
  PrintSettings,
} from "../../src/ui/print/types.js";
import type { PrintAgentConnection } from "../../src/ui/print/agent.js";

const connection: PrintAgentConnection = {
  apiBaseUrl: "http://127.0.0.1:43123",
  connectionToken: "test-connection-token-with-at-least-32-characters",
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
  colorModeId: "driver-black-and-white",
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

test("adds bearer authorization to protected requests", async () => {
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
      colorMode: {
        modes: [
          { id: "driver-color", label: "Color", semanticLabel: "Color" },
          { id: "driver-black-and-white", label: "Grayscale", semanticLabel: "Black and white" },
        ],
        defaultModeId: "driver-color",
      },
    }),
    jsonResponse(settings),
    new Response(null, { status: 204 }),
    jsonResponse([profile]),
    jsonResponse(profile),
    jsonResponse(job),
    jsonResponse(job),
    jsonResponse([job]),
    jsonResponse({ ...job, status: "paused", canPause: false, canResume: true }),
    jsonResponse({ ...job, status: "printing", canPause: true, canResume: false }),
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
  const api = createPrintApi(connection, fetchImpl);
  const photoFile = new File(["synthetic photo bytes"], "portrait photo.png", {
    type: "image/png",
  });
  const profileFile = new File(["local ICC profile"], "paper.icc");

  assert.deepEqual(await api.uploadImage(photoFile), metadata);
  assert.deepEqual(await api.getImageMetadata("image/1"), metadata);
  await api.renderPreview("image-1", settings, true);
  await api.listPrinters();
  await api.getPrinterCapabilities("Photo Printer", "4x6", "matte");
  await api.getPrinterSettings("Photo Printer");
  await api.savePrinterSettings("Photo Printer", settings);
  await api.listProfiles();
  await api.importProfile(profileFile);
  await api.createPrintJob("image-1", settings);
  await api.getPrintJob("job/1");
  await api.listPrintQueue();
  await api.pausePrintJob("job/1");
  await api.resumePrintJob("job/1");
  await api.cancelPrintJob("job/1");
  await api.listPresets();
  await api.listPrintLogs();

  assert.deepEqual(
    requests.map(({ url }) => url),
    [
      `${connection.apiBaseUrl}/api/images`,
      `${connection.apiBaseUrl}/api/images/image-1`,
      `${connection.apiBaseUrl}/api/images/image%2F1`,
      `${connection.apiBaseUrl}/api/images/image-1/preview`,
      `${connection.apiBaseUrl}/api/printers`,
      `${connection.apiBaseUrl}/api/printers/Photo%20Printer/capabilities?paperSizeId=4x6&mediaTypeId=matte`,
      `${connection.apiBaseUrl}/api/printers/Photo%20Printer/settings`,
      `${connection.apiBaseUrl}/api/printers/Photo%20Printer/settings`,
      `${connection.apiBaseUrl}/api/profiles`,
      `${connection.apiBaseUrl}/api/profiles`,
      `${connection.apiBaseUrl}/api/print/jobs`,
      `${connection.apiBaseUrl}/api/print/jobs/job%2F1`,
      `${connection.apiBaseUrl}/api/print/queue`,
      `${connection.apiBaseUrl}/api/print/jobs/job%2F1/pause`,
      `${connection.apiBaseUrl}/api/print/jobs/job%2F1/resume`,
      `${connection.apiBaseUrl}/api/print/jobs/job%2F1/cancel`,
      `${connection.apiBaseUrl}/api/presets`,
      `${connection.apiBaseUrl}/api/logs/prints`,
    ],
  );
  assert.equal(replies.length, 0);
  for (const { url, init } of requests) {
    assert.equal(new URL(url).origin, connection.apiBaseUrl);
    assert.equal(
      new Headers(init?.headers).get("Authorization"),
      `Bearer ${connection.connectionToken}`,
    );
    assert.equal(init?.credentials, "omit");
  }
  assert.equal(requests.some(({ url }) => url.includes("/api/session/")), false);
  assert.equal(requests[0]?.init?.method, "POST");
  assert.equal(requests[0]?.init?.body, photoFile, "the browser-selected image bytes are uploaded");
  const previewRequest = requests.find(({ url }) => url.endsWith("/api/images/image-1/preview"));
  assert.equal(
    previewRequest?.init?.body,
    JSON.stringify({ settings, softProof: true }),
  );
  assert.equal(
    new Headers(requests[0]?.init?.headers).get("Content-Type"),
    "application/octet-stream",
  );
  assert.equal(
    new Headers(requests[0]?.init?.headers).get("X-Photo-Filename"),
    "portrait%20photo.png",
  );
  assert.ok(requests[9]?.init?.body instanceof FormData, "profile import stays a local form upload");
  assert.equal(requests[10]?.init?.body instanceof File, false);
  assert.equal(requests[12]?.init?.method, "GET", "the local queue is read from the Print Agent");
  assert.equal(requests[13]?.init?.method, "POST", "pausing changes the local Print Agent job");
  assert.equal(requests[14]?.init?.method, "POST", "resuming changes the local Print Agent job");
  assert.equal(requests[17]?.init?.method, "GET", "print logs are read from the local API");
});

test("reports API and local-network failures as recoverable errors", async () => {
  const api = createPrintApi(connection, async () => jsonResponse({
    error: { code: "AGENT_BUSY", message: "The Print Agent is busy." },
  }, 503));
  await assert.rejects(api.listPrinters(), (error: unknown) => {
    assert.ok(error instanceof PrintApiError);
    assert.equal(error.status, 503);
    assert.equal(error.recoverable, true);
    assert.equal(error.message, "The Print Agent is busy.");
    return true;
  });

  const unavailableApi = createPrintApi(connection, async () => {
    throw new TypeError("Failed to fetch");
  });
  await assert.rejects(unavailableApi.listPrinters(), (error: unknown) => {
    assert.ok(error instanceof PrintApiError);
    assert.equal(error.status, null);
    assert.equal(error.recoverable, true);
    return true;
  });

  const cancelledApi = createPrintApi(connection, async () => {
    throw new DOMException("Request aborted", "AbortError");
  });
  await assert.rejects(
    cancelledApi.listPrinters(),
    { name: "AbortError" },
  );
});

test("accepts unknown spooler states in saved print history", async () => {
  const entry = {
    timestamp: "2030-01-01T00:00:00.000Z",
    imageFileName: "portrait.jpg",
    printerName: "Photo Printer",
    paperName: "4 × 6",
    profileName: null,
    jobStatus: "unknown",
  };
  const api = createPrintApi(connection, async () => jsonResponse([entry]));

  assert.deepEqual(await api.listPrintLogs(), [entry]);
});

test("preserves unsupported-capability and driver-fallback warnings", async () => {
  const body = {
    error: {
      code: "CAPABILITY_UNAVAILABLE",
      message: "Printer capabilities could not be read.",
      warnings: ["Driver defaults are being used."],
    },
  };
  const api = createPrintApi(connection, async () => jsonResponse(body, 422));
  await assert.rejects(
    api.getPrinterCapabilities("Photo Printer", "4x6", "glossy"),
    (error: unknown) => {
    assert.ok(error instanceof PrintApiError);
    assert.deepEqual(error.responseBody, body);
    assert.deepEqual(error.warnings, ["Driver defaults are being used."]);
    assert.equal(error.status, 422);
    return true;
    },
  );
});

test("validates the loopback URL and token before making API requests", () => {
  let fetchCalls = 0;
  const fetchImpl: typeof fetch = async () => {
    fetchCalls++;
    return jsonResponse([]);
  };

  for (const apiBaseUrl of [
    "https://127.0.0.1:43123",
    "http://localhost:43123",
    "http://127.0.0.1:43123/api",
  ]) {
    assert.throws(
      () => createPrintApi({ ...connection, apiBaseUrl }, fetchImpl),
      TypeError,
    );
  }
  assert.throws(
    () => createPrintApi({ ...connection, connectionToken: "" }, fetchImpl),
    TypeError,
  );
  assert.equal(fetchCalls, 0);
});
