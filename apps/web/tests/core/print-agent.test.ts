import { test } from "node:test";
import assert from "node:assert/strict";
import { SITE_URL } from "../../src/config.js";
import {
  consumePrintAgentHandoff,
  exchangePrintAgentHandoff,
  printAgentLaunchUrl,
} from "../../src/ui/print/agent.js";

test("clears the fragment before parsing a handoff and rejects invalid ports, missing tickets, and duplicate fields", () => {
  const cleanUrl = `${SITE_URL}/print-studio/`;
  const calls: string[] = [];
  const replaceUrl = (url: string) => calls.push(url);

  const valid = consumePrintAgentHandoff(
    "#port=43123&handoff=one-time-ticket",
    cleanUrl,
    replaceUrl,
  );
  assert.deepEqual(calls, [cleanUrl]);
  assert.deepEqual(valid, { port: 43123, ticket: "one-time-ticket" });

  for (const hash of [
    "#port=0&handoff=ticket",
    "#port=65536&handoff=ticket",
    "#port=abc&handoff=ticket",
    "#port=43123",
    "#handoff=ticket",
    "#port=43123&handoff=",
    "#port=43123&handoff=first&handoff=second",
    "#port=43123&port=43124&handoff=ticket",
    "#port=43123&handoff=ticket&extra=value",
  ]) {
    assert.equal(
      consumePrintAgentHandoff(hash, cleanUrl, replaceUrl),
      null,
      hash,
    );
    assert.equal(calls.at(-1), cleanUrl, `fragment cleared for ${hash}`);
  }

});

test("builds the registered agent URL only for the public Print Studio return URL", () => {
  const returnUrl = `${SITE_URL}/print-studio/`;
  const launchUrl = printAgentLaunchUrl(returnUrl);
  const parsed = new URL(launchUrl);
  assert.equal(parsed.protocol, "photomaster-print:");
  assert.equal(parsed.hostname, "connect");
  assert.equal(parsed.searchParams.get("return"), returnUrl);

  for (const invalidUrl of [
    `${SITE_URL}/studio/`,
    `${SITE_URL}/print-studio/#handoff=secret`,
    "https://evil.example/print-studio/",
    "http://photomaster.example/print-studio/",
  ]) {
    assert.throws(() => printAgentLaunchUrl(invalidUrl));
  }
});

test("exchanges a one-time handoff with the local session endpoint and rejects failed responses", async () => {
  const requests: Array<{ input: RequestInfo | URL; init?: RequestInit }> = [];
  const expiresAt = new Date(Date.now() + 24 * 60 * 60 * 1000).toISOString();
  const fetchImpl: typeof fetch = async (input, init) => {
    requests.push({ input, init });
    return new Response(JSON.stringify({
      sessionToken: "session-secret",
      expiresAt,
    }), { status: 200, headers: { "Content-Type": "application/json" } });
  };

  const session = await exchangePrintAgentHandoff(
    { port: 43123, ticket: "one-time-ticket" },
    fetchImpl,
  );
  assert.equal(requests.length, 1);
  assert.equal(requests[0]?.input, "http://127.0.0.1:43123/api/session/exchange");
  assert.equal(requests[0]?.init?.method, "POST");
  assert.equal(requests[0]?.init?.redirect, "error");
  assert.deepEqual(
    JSON.parse(String(requests[0]?.init?.body)),
    { handoff: "one-time-ticket" },
  );
  const headers = new Headers(requests[0]?.init?.headers);
  assert.equal(headers.get("Content-Type"), "application/json");
  assert.equal(headers.has("X-Session-Token"), false);
  assert.deepEqual(session, {
    apiBaseUrl: "http://127.0.0.1:43123",
    sessionToken: "session-secret",
    expiresAt,
  });
  assert.equal(JSON.stringify(session).includes("one-time-ticket"), false);

  let invalidFetchCalls = 0;
  await assert.rejects(
    exchangePrintAgentHandoff(
      { port: 65536, ticket: "one-time-ticket" },
      async () => {
        invalidFetchCalls += 1;
        return new Response(null, { status: 200 });
      },
    ),
  );
  assert.equal(invalidFetchCalls, 0);

  await assert.rejects(
    exchangePrintAgentHandoff(
      { port: 43123, ticket: "one-time-ticket" },
      async () => new Response(
        JSON.stringify({ error: { code: "HANDOFF_EXPIRED" } }),
        { status: 401 },
      ),
    ),
  );
  await assert.rejects(
    exchangePrintAgentHandoff(
      { port: 43123, ticket: "one-time-ticket" },
      async () => new Response(
        JSON.stringify({
          sessionToken: "session-secret",
          expiresAt: new Date(Date.now() - 60_000).toISOString(),
        }),
        { status: 200 },
      ),
    ),
    /invalid session/,
  );
  await assert.rejects(
    exchangePrintAgentHandoff(
      { port: 43123, ticket: "one-time-ticket" },
      async () => new Response(
        JSON.stringify({ sessionToken: "", expiresAt: "not-a-date" }),
        { status: 200 },
      ),
    ),
  );
});
