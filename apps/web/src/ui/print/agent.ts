import { SITE_URL } from "../../config.js";

export interface PrintAgentHandoff {
  port: number;
  ticket: string;
}

export interface PrintAgentSession {
  apiBaseUrl: string;
  sessionToken: string;
  expiresAt: string;
}

const printStudioUrl = new URL("/print-studio/", SITE_URL).href;

export function consumePrintAgentHandoff(
  hash: string,
  cleanUrl: string,
  replaceUrl: (url: string) => void,
): PrintAgentHandoff | null {
  replaceUrl(cleanUrl);
  if (!hash.startsWith("#")) return null;

  const params = new URLSearchParams(hash.slice(1));
  const keys = [...params.keys()];
  if (
    keys.length !== 2 ||
    keys.some((key) => key !== "port" && key !== "handoff") ||
    params.getAll("port").length !== 1 ||
    params.getAll("handoff").length !== 1
  ) {
    return null;
  }

  const portValue = params.get("port")!;
  const ticket = params.get("handoff")!;
  if (!/^\d+$/.test(portValue) || !ticket) return null;

  const port = Number(portValue);
  if (!Number.isInteger(port) || port < 1 || port > 65535) return null;
  return { port, ticket };
}

export function printAgentLaunchUrl(returnUrl: string): string {
  if (returnUrl !== printStudioUrl) {
    throw new TypeError("Print Agent launch requires the public Print Studio URL");
  }
  return `photomaster-print://connect?return=${encodeURIComponent(printStudioUrl)}`;
}

export async function exchangePrintAgentHandoff(
  handoff: PrintAgentHandoff,
  fetchImpl: typeof fetch = fetch,
): Promise<PrintAgentSession> {
  if (
    !handoff ||
    !Number.isInteger(handoff.port) ||
    handoff.port < 1 ||
    handoff.port > 65535 ||
    typeof handoff.ticket !== "string" ||
    !handoff.ticket
  ) {
    throw new TypeError("Invalid Print Agent handoff");
  }

  const apiBaseUrl = `http://127.0.0.1:${handoff.port}`;
  const response = await fetchImpl(`${apiBaseUrl}/api/session/exchange`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handoff: handoff.ticket }),
    credentials: "omit",
    cache: "no-store",
    redirect: "error",
  });
  if (response.status !== 200) {
    throw new Error("Print Agent session exchange failed");
  }

  const body: unknown = await response.json();
  if (
    !body ||
    typeof body !== "object" ||
    Array.isArray(body) ||
    Object.keys(body).length !== 2 ||
    !("sessionToken" in body) ||
    !("expiresAt" in body) ||
    typeof body.sessionToken !== "string" ||
    !body.sessionToken ||
    typeof body.expiresAt !== "string" ||
    !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(body.expiresAt) ||
    !Number.isFinite(Date.parse(body.expiresAt))
  ) {
    throw new Error("Print Agent returned an invalid session");
  }
  if (Date.parse(body.expiresAt) <= Date.now()) {
    throw new Error("Print Agent returned an invalid session");
  }

  return {
    apiBaseUrl,
    sessionToken: body.sessionToken,
    expiresAt: body.expiresAt,
  };
}
