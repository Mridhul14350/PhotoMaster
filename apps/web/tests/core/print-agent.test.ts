import assert from "node:assert/strict";
import { test } from "node:test";
import {
  clearSavedPrintAgentConnection,
  normalizePrintAgentApiUrl,
  readSavedPrintAgentConnection,
  savePrintAgentConnection,
  type PrintAgentConnection,
} from "../../src/ui/print/agent.js";

class MemoryStorage implements Storage {
  private readonly values = new Map<string, string>();

  get length() {
    return this.values.size;
  }

  clear() {
    this.values.clear();
  }

  getItem(key: string) {
    return this.values.get(key) ?? null;
  }

  key(index: number) {
    return [...this.values.keys()][index] ?? null;
  }

  removeItem(key: string) {
    this.values.delete(key);
  }

  setItem(key: string, value: string) {
    this.values.set(key, value);
  }
}

const connection: PrintAgentConnection = {
  apiBaseUrl: "http://127.0.0.1:43123",
  connectionToken: "a".repeat(43),
};

test("normalizes the exact loopback API URL and optional root slash", () => {
  assert.equal(normalizePrintAgentApiUrl("http://127.0.0.1:43123"), connection.apiBaseUrl);
  assert.equal(normalizePrintAgentApiUrl(" http://127.0.0.1:43123/ "), connection.apiBaseUrl);
  assert.equal(normalizePrintAgentApiUrl("http://127.0.0.1:1"), "http://127.0.0.1:1");
  assert.equal(
    normalizePrintAgentApiUrl("http://127.0.0.1:65535"),
    "http://127.0.0.1:65535",
  );
});

test("rejects malformed or non-loopback API URLs", () => {
  for (const value of [
    "",
    "http://127.0.0.1",
    "http://127.0.0.1:0",
    "http://127.0.0.1:65536",
    "http://localhost:43123",
    "http://127.0.0.2:43123",
    "http://[::1]:43123",
    "https://127.0.0.1:43123",
    "http://user:pass@127.0.0.1:43123",
    "http://127.0.0.1:43123/api",
    "http://127.0.0.1:43123?token=secret",
    "http://127.0.0.1:43123#fragment",
    "http://127.0.0.1:43123?",
    "http://127.0.0.1:43123#",
  ]) {
    assert.throws(() => normalizePrintAgentApiUrl(value), TypeError, value);
  }
});

test("saves, restores, and clears a validated connection in the provided storage", () => {
  const storage = new MemoryStorage();

  assert.equal(readSavedPrintAgentConnection(storage), null);
  savePrintAgentConnection(storage, connection);
  assert.deepEqual(readSavedPrintAgentConnection(storage), connection);
  clearSavedPrintAgentConnection(storage);
  assert.equal(readSavedPrintAgentConnection(storage), null);
});

test("rejects malformed saved connection data instead of treating it as disconnected", () => {
  const storage = new MemoryStorage();
  storage.setItem("photomaster.printAgentConnection.v1", "{bad json");
  assert.throws(() => readSavedPrintAgentConnection(storage));

  storage.setItem(
    "photomaster.printAgentConnection.v1",
    JSON.stringify({ apiBaseUrl: "http://localhost:43123", connectionToken: "secret" }),
  );
  assert.throws(() => readSavedPrintAgentConnection(storage));

  storage.setItem(
    "photomaster.printAgentConnection.v1",
    JSON.stringify({ ...connection, extra: true }),
  );
  assert.throws(() => readSavedPrintAgentConnection(storage));
});

test("surfaces storage access failures for read, save, and clear", () => {
  const brokenStorage: Storage = {
    get length(): number { throw new Error("storage denied"); },
    clear() { throw new Error("storage denied"); },
    getItem(): string | null { throw new Error("storage denied"); },
    key(): string | null { throw new Error("storage denied"); },
    removeItem() { throw new Error("storage denied"); },
    setItem() { throw new Error("storage denied"); },
  };

  assert.throws(() => readSavedPrintAgentConnection(brokenStorage));
  assert.throws(() => savePrintAgentConnection(brokenStorage, connection));
  assert.throws(() => clearSavedPrintAgentConnection(brokenStorage));
});
