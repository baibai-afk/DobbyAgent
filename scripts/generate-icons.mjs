/**
 * Render build/icon.svg into frontend PNGs, favicon.ico, and build/icon.ico.
 * Run: node scripts/generate-icons.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";
import pngToIco from "png-to-ico";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, "..");
const masterSvg = path.join(root, "build", "icon.svg");
const publicDir = path.join(root, "frontend", "public");
const buildDir = path.join(root, "build");

const svgBuffer = fs.readFileSync(masterSvg);

const pngSizes = [
  { name: "icon-16.png", size: 16 },
  { name: "icon-32.png", size: 32 },
  { name: "icon-48.png", size: 48 },
  { name: "icon-180.png", size: 180 },
  { name: "icon-192.png", size: 192 },
  { name: "icon-512.png", size: 512 },
];

for (const { name, size } of pngSizes) {
  const out = path.join(publicDir, name);
  await sharp(svgBuffer, { density: Math.max(72, size * 2) })
    .resize(size, size, { fit: "fill" })
    .png({ compressionLevel: 9 })
    .toFile(out);
  console.log(`wrote ${path.relative(root, out)}`);
}

const icoSizes = [16, 32, 48, 64, 128, 256];
const icoPngBuffers = await Promise.all(
  icoSizes.map((size) =>
    sharp(svgBuffer, { density: Math.max(72, size * 2) })
      .resize(size, size, { fit: "fill" })
      .png()
      .toBuffer(),
  ),
);

const icoBuffer = await pngToIco(icoPngBuffers);
for (const out of [path.join(publicDir, "favicon.ico"), path.join(buildDir, "icon.ico")]) {
  fs.writeFileSync(out, icoBuffer);
  console.log(`wrote ${path.relative(root, out)}`);
}
