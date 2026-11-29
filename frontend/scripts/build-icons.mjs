import { mkdir, readFile, writeFile } from "node:fs/promises";
import { Resvg } from "@resvg/resvg-js";

// SVG is the editable source of truth. MyGo makes ICNS/ICO from icon.png,
// while webconsole, oauthpage, and frontend/index.html consume the synced
// brandicon assets derived here.
const resourcesDir = new URL("../../console/resources/", import.meta.url);
const brandiconDir = new URL("../../console/internal/brandicon/", import.meta.url);

const rawViewBox = 'viewBox="0 0 1254 1254"';
const trimmedViewBox = 'viewBox="120 120 1014 1014"';

function trimDesktopIconGutter(svgText) {
  if (!svgText.includes(rawViewBox)) {
    throw new Error(
      `Expected ${rawViewBox} in console/resources/icon.svg so inline/web icons can trim the desktop gutter`,
    );
  }
  return svgText.replace(rawViewBox, trimmedViewBox);
}

function renderPng(svgText, width, background) {
  const opts = {
    fitTo: { mode: "width", value: width },
    font: { loadSystemFonts: false },
  };
  if (background) {
    opts.background = background;
  }
  return new Resvg(svgText, opts).render().asPng();
}

function encodePngIco(entries) {
  // Standard ICO container embedding PNG frames (supported by all modern browsers).
  const headerSize = 6;
  const dirEntrySize = 16;
  const header = Buffer.alloc(headerSize + entries.length * dirEntrySize);
  header.writeUInt16LE(0, 0); // reserved
  header.writeUInt16LE(1, 2); // type: 1 = icon
  header.writeUInt16LE(entries.length, 4);

  let offset = header.length;
  const chunks = [header];
  for (let i = 0; i < entries.length; i++) {
    const { size, png } = entries[i];
    const entryOffset = headerSize + i * dirEntrySize;
    const dimByte = size >= 256 ? 0 : size;
    header.writeUInt8(dimByte, entryOffset + 0); // width
    header.writeUInt8(dimByte, entryOffset + 1); // height
    header.writeUInt8(0, entryOffset + 2); // color palette count
    header.writeUInt8(0, entryOffset + 3); // reserved
    header.writeUInt16LE(1, entryOffset + 4); // color planes
    header.writeUInt16LE(32, entryOffset + 6); // bits per pixel
    header.writeUInt32LE(png.length, entryOffset + 8); // image data length
    header.writeUInt32LE(offset, entryOffset + 12); // image data offset
    offset += png.length;
    chunks.push(Buffer.from(png));
  }
  return Buffer.concat(chunks);
}

const checkOnly = process.argv.includes("--check");

const rawSvgBuf = await readFile(new URL("icon.svg", resourcesDir));
const rawSvg = rawSvgBuf.toString("utf8");
const trimmedSvg = trimDesktopIconGutter(rawSvg);

const desktopPng = renderPng(rawSvg, 1024);

// iOS fills transparent areas of apple-touch-icon with black, so render on solid white.
const appleTouchPng = renderPng(trimmedSvg, 180, "#ffffff");

const faviconIco = encodePngIco([
  { size: 16, png: renderPng(trimmedSvg, 16) },
  { size: 32, png: renderPng(trimmedSvg, 32) },
  { size: 48, png: renderPng(trimmedSvg, 48) },
]);

const targets = [
  {
    label: "console/resources/icon.png",
    url: new URL("icon.png", resourcesDir),
    data: Buffer.from(desktopPng),
  },
  {
    label: "console/internal/brandicon/icon.svg",
    url: new URL("icon.svg", brandiconDir),
    data: rawSvgBuf,
  },
  {
    label: "console/internal/brandicon/favicon.svg",
    url: new URL("favicon.svg", brandiconDir),
    data: Buffer.from(trimmedSvg, "utf8"),
  },
  {
    label: "console/internal/brandicon/apple-touch-icon.png",
    url: new URL("apple-touch-icon.png", brandiconDir),
    data: Buffer.from(appleTouchPng),
  },
  {
    label: "console/internal/brandicon/favicon.ico",
    url: new URL("favicon.ico", brandiconDir),
    data: faviconIco,
  },
];

if (checkOnly) {
  const drifted = [];
  for (const target of targets) {
    try {
      const current = await readFile(target.url);
      if (!current.equals(target.data)) {
        drifted.push(target.label);
      }
    } catch {
      drifted.push(`${target.label} (missing)`);
    }
  }
  if (drifted.length > 0) {
    console.error(
      `Generated icon assets are out of sync with console/resources/icon.svg: ${drifted.join(", ")}. Run \`npm --prefix frontend run icons\`.`,
    );
    process.exit(1);
  }
  console.log("Verified desktop icon.png and brandicon web/favicon assets match icon.svg");
} else {
  await mkdir(brandiconDir, { recursive: true });
  for (const target of targets) {
    await writeFile(target.url, target.data);
  }
  console.log(
    "Generated desktop icon.png and synced brandicon web/favicon assets from icon.svg",
  );
}
