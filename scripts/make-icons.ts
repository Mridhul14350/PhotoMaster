// One-off: renders public/logo.png into the favicon and PWA icons under public/ and public/icons/.
// Run: ./node_modules/.bin/tsx scripts/make-icons.ts
import { mkdir, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import sharp from "sharp";

const root = resolve(import.meta.dirname, "..");
const logo = resolve(root, "public/logo.png");
const BG = "#193d37";
const out = resolve(root, "public/icons");
await mkdir(out, { recursive: true });

const square = (size: number) =>
  sharp(logo).resize(size, size).png({ compressionLevel: 9 }).toBuffer();
// Logo centred on the brand colour, for full-bleed icons.
const fullBleed = async (scale: number, size: number) => {
  const inner = await sharp(logo)
    .resize(Math.round(size * scale), Math.round(size * scale))
    .png()
    .toBuffer();
  return sharp({ create: { width: size, height: size, channels: 4, background: BG } })
    .composite([{ input: inner, gravity: "centre" }])
    .png({ compressionLevel: 9 })
    .toBuffer();
};
const write = (file: string, buf: Buffer) => writeFile(file, buf);

await write(resolve(root, "public/favicon.png"), await square(64));
await write(resolve(out, "icon-192.png"), await square(192));
await write(resolve(out, "icon-512.png"), await square(512));
// Maskable: content inside the central 80% safe zone.
await write(resolve(out, "maskable-512.png"), await fullBleed(0.8, 512));
// iOS rounds the corners itself and fills transparency with black, so full bleed.
await write(resolve(out, "apple-touch-icon.png"), await fullBleed(0.9, 180));
console.log("Icons written to public/ and public/icons/");
