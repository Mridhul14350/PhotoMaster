import { test } from "node:test";
import assert from "node:assert/strict";
import { PRESETS, getPreset, PortraitError } from "../../src/core/index.js";

test("every head rule fits inside the photo height, and only 2 × 2 in has an eye-line rule", () => {
  for (const preset of PRESETS) {
    assert.ok(preset.headMinMm !== undefined && preset.headMaxMm !== undefined, preset.id);
    assert.ok(0 < preset.headMinMm! && preset.headMinMm! <= preset.headMaxMm! && preset.headMaxMm! <= preset.heightMm, preset.id);
  }
  assert.deepEqual(
    PRESETS.filter((p) => p.eyeMinMm !== undefined).map((p) => p.id),
    ["2x2"],
  );
  const eyed = getPreset("2x2");
  assert.ok(0 < eyed.eyeMinMm! && eyed.eyeMinMm! <= eyed.eyeMaxMm! && eyed.eyeMaxMm! <= eyed.heightMm);
});

test("getPreset returns a copy, so editing it cannot change the shared preset", () => {
  const copy = getPreset("35x45");
  copy.widthMm = 1;
  assert.equal(getPreset("35x45").widthMm, 35);
});

test("getPreset rejects unknown ids, including removed legacy and document ids, with INVALID_PRESET", () => {
  for (const id of ["us-passport", "uk-passport", "au-passport", "general-id", "us-online", "uk-online", "dv-lottery"]) {
    assert.throws(
      () => getPreset(id),
      (e: unknown) => e instanceof PortraitError && e.code === "INVALID_PRESET",
      id,
    );
  }
});
