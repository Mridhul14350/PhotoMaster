import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { FONT_DIR } from "../../scripts/lib/outline-font.js";

test("social-card fonts resolve from the root dependency installation", () => {
  const font = FONT_DIR(
    "instrument-serif",
    "instrument-serif-latin-400-normal.woff",
  );
  assert.ok(existsSync(font), `Expected the installed font at ${font}`);
});
