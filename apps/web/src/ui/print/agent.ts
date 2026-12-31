export interface PrintAgentConnection {
  apiBaseUrl: string;
  connectionToken: string;
}

export const PRINT_AGENT_CONNECTION_STORAGE_KEY = "photomaster.printAgentConnection.v1";

export class PrintAgentConnectionError extends Error {
  constructor(
    readonly code: "STORAGE_UNAVAILABLE" | "SAVED_CONNECTION_INVALID",
    message: string,
    options?: ErrorOptions,
  ) {
    super(message, options);
    this.name = "PrintAgentConnectionError";
  }
}

export function normalizePrintAgentApiUrl(value: string): string {
  if (typeof value !== "string") {
    throw new TypeError("Enter a loopback API URL such as http://127.0.0.1:43123.");
  }
  const match = /^http:\/\/127\.0\.0\.1:(\d+)\/?$/.exec(value.trim());
  if (!match) {
    throw new TypeError("Enter a loopback API URL such as http://127.0.0.1:43123.");
  }

  const port = Number(match[1]);
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new TypeError("The Print Agent API URL must include a valid port.");
  }
  return `http://127.0.0.1:${port}`;
}

function validateConnection(value: unknown): PrintAgentConnection {
  if (
    value === null ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    Object.keys(value).length !== 2 ||
    !("apiBaseUrl" in value) ||
    !("connectionToken" in value) ||
    typeof value.apiBaseUrl !== "string" ||
    typeof value.connectionToken !== "string" ||
    value.connectionToken.length < 32 ||
    Array.from(value.connectionToken).some((character) => {
      const code = character.charCodeAt(0);
      return code < 0x21 || code > 0x7e;
    })
  ) {
    throw new TypeError("The saved Print Agent connection is invalid.");
  }

  return {
    apiBaseUrl: normalizePrintAgentApiUrl(value.apiBaseUrl),
    connectionToken: value.connectionToken,
  };
}

function storageFailure(cause: unknown): PrintAgentConnectionError {
  return new PrintAgentConnectionError(
    "STORAGE_UNAVAILABLE",
    "This tab cannot access saved Print Agent connections.",
    { cause },
  );
}

export function readSavedPrintAgentConnection(storage: Storage): PrintAgentConnection | null {
  let serialized: string | null;
  try {
    serialized = storage.getItem(PRINT_AGENT_CONNECTION_STORAGE_KEY);
  } catch (cause) {
    throw storageFailure(cause);
  }
  if (serialized === null) return null;

  try {
    return validateConnection(JSON.parse(serialized) as unknown);
  } catch (cause) {
    throw new PrintAgentConnectionError(
      "SAVED_CONNECTION_INVALID",
      "The saved Print Agent connection is invalid. Enter the URL and token again.",
      { cause },
    );
  }
}

export function savePrintAgentConnection(storage: Storage, connection: PrintAgentConnection): void {
  const validated = validateConnection(connection);
  try {
    storage.setItem(PRINT_AGENT_CONNECTION_STORAGE_KEY, JSON.stringify(validated));
  } catch (cause) {
    throw storageFailure(cause);
  }
}

export function clearSavedPrintAgentConnection(storage: Storage): void {
  try {
    storage.removeItem(PRINT_AGENT_CONNECTION_STORAGE_KEY);
  } catch (cause) {
    throw storageFailure(cause);
  }
}
