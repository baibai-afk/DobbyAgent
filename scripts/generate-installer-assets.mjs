/**
 * NSIS installer sidebar/header BMPs — Orion Agent brand (icon gradient + green accent).
 * Run: node scripts/generate-installer-assets.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import sharp from "sharp";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, "..");
const buildDir = path.join(root, "build");
const iconSvg = path.join(buildDir, "icon.svg");
const pkg = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
const version = pkg.version || "0.0.0";

const ACCENT = "#26c485";
const FOREGROUND = "#f4fbf8";
const MUTED = "#b8d4c8";

function encodeBmp24(width, height, rgbTopDown) {
  const rowStride = Math.ceil((width * 3) / 4) * 4;
  const pixelDataSize = rowStride * height;
  const buf = Buffer.alloc(54 + pixelDataSize);
  buf.write("BM", 0);
  buf.writeUInt32LE(54 + pixelDataSize, 2);
  buf.writeUInt32LE(54, 10);
  buf.writeUInt32LE(40, 14);
  buf.writeInt32LE(width, 18);
  buf.writeInt32LE(height, 22);
  buf.writeUInt16LE(1, 26);
  buf.writeUInt16LE(24, 28);
  buf.writeUInt32LE(pixelDataSize, 34);

  let dst = 54;
  for (let y = height - 1; y >= 0; y -= 1) {
    const rowStart = y * width * 3;
    for (let x = 0; x < width; x += 1) {
      const i = rowStart + x * 3;
      buf[dst++] = rgbTopDown[i + 2];
      buf[dst++] = rgbTopDown[i + 1];
      buf[dst++] = rgbTopDown[i];
    }
    dst += rowStride - width * 3;
  }
  return buf;
}

async function toBmpFile(outPath, pipeline) {
  const { data, info } = await pipeline.removeAlpha().raw().toBuffer({ resolveWithObject: true });
  fs.writeFileSync(outPath, encodeBmp24(info.width, info.height, data));
  console.log(`wrote ${path.relative(root, outPath)} (${info.width}x${info.height})`);
}

function sidebarOverlaySvg(width, height) {
  return Buffer.from(`<svg width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="fade" x1="0" y1="0.55" x2="0" y2="1">
      <stop offset="0%" stop-color="#021611" stop-opacity="0"/>
      <stop offset="100%" stop-color="#021611" stop-opacity="0.92"/>
    </linearGradient>
  </defs>
  <rect width="${width}" height="${height}" fill="url(#fade)"/>
  <rect x="0" y="${height - 4}" width="${width}" height="4" fill="${ACCENT}"/>
  <text x="82" y="248" text-anchor="middle" fill="${FOREGROUND}" font-family="Segoe UI, Microsoft YaHei UI, sans-serif" font-size="15" font-weight="700">Orion Agent</text>
  <text x="82" y="268" text-anchor="middle" fill="${MUTED}" font-family="Segoe UI, Microsoft YaHei UI, sans-serif" font-size="9">Local AI Assistant</text>
  <text x="82" y="286" text-anchor="middle" fill="${ACCENT}" font-family="Segoe UI, Microsoft YaHei UI, sans-serif" font-size="8.5">v${version}</text>
</svg>`);
}

function headerOverlaySvg(width, height) {
  return Buffer.from(`<svg width="${width}" height="${height}" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="hdr" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="#032820"/>
      <stop offset="100%" stop-color="#043D2E"/>
    </linearGradient>
  </defs>
  <rect width="${width}" height="${height}" fill="url(#hdr)"/>
  <rect x="0" y="${height - 3}" width="${width}" height="3" fill="${ACCENT}"/>
  <text x="48" y="24" fill="${FOREGROUND}" font-family="Segoe UI, Microsoft YaHei UI, sans-serif" font-size="12" font-weight="700">Orion Agent</text>
  <text x="48" y="40" fill="${MUTED}" font-family="Segoe UI, Microsoft YaHei UI, sans-serif" font-size="8.5">Setup Wizard</text>
</svg>`);
}

async function renderIcon(size) {
  return sharp(iconSvg, { density: Math.max(96, size * 3) })
    .resize(size, size, { fit: "fill" })
    .png()
    .toBuffer();
}

const sidebarW = 164;
const sidebarH = 314;

const sidebarBase = await sharp(iconSvg, { density: 320 })
  .resize(sidebarW, sidebarH, { fit: "cover", position: "centre" })
  .png()
  .toBuffer();

await toBmpFile(path.join(buildDir, "installerSidebar.bmp"), sharp(sidebarBase).composite([
  { input: sidebarOverlaySvg(sidebarW, sidebarH), top: 0, left: 0 },
]));

fs.copyFileSync(
  path.join(buildDir, "installerSidebar.bmp"),
  path.join(buildDir, "uninstallerSidebar.bmp"),
);

const headerW = 150;
const headerH = 57;
const headerIcon = 36;
const headerIconBuf = await renderIcon(headerIcon);

await toBmpFile(path.join(buildDir, "installerHeader.bmp"), sharp(headerOverlaySvg(headerW, headerH)).composite([
  { input: headerIconBuf, top: 10, left: 8 },
]));

const iconIco = path.join(buildDir, "icon.ico");
if (!fs.existsSync(iconIco)) {
  throw new Error(`Missing ${iconIco}. Run: npm run icons`);
}
console.log(`installer assets OK (icon: ${iconIco})`);
