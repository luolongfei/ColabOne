import { colabOneDramaBoardMedia } from "./colabOneDramaBoards";
import {
  colabOneDramaId,
  type ColabOneDramaDesk,
  type ColabOneDramaPlan,
} from "./colabOneShortDrama";
import {
  colabOneDramaResolveCssFont,
  colabOneDramaSubtitleText,
  type ColabOneDramaCardStyle,
  type ColabOneDramaSubtitleStyle,
} from "./colabOneDramaSubtitles";

export function colabOneDramaPhotoKeys(desk: ColabOneDramaDesk) {
  const keys = new Set(desk.library.flatMap((role) => role.photos));
  function include(plan: ColabOneDramaPlan) {
    if (plan.subtitles?.style.customFontKey)
      keys.add(plan.subtitles.style.customFontKey);
    if (plan.cardStyle?.customFontKey) keys.add(plan.cardStyle.customFontKey);
    for (const role of plan.roles) for (const key of role.photos) keys.add(key);
    for (const key of colabOneDramaBoardMedia(plan)) keys.add(key);
    for (const shot of plan.shots) {
      for (const key of [
        shot.image,
        shot.firstFrame,
        shot.lastFrame,
        shot.motion?.key,
      ])
        if (key) keys.add(key);
    }
  }
  for (const project of desk.projects) {
    include(project);
    if (project.pendingLinks) include(project.pendingLinks.plan);
    for (const version of project.versions) include(version.plan);
  }
  return keys;
}

// Photos are immutable. A keystroke only persists the small edit list, never another copy of every image.
export class ColabOneDramaStorage {
  private db?: IDBDatabase;
  private saveQueue: Promise<void> = Promise.resolve();
  async open(
    scope: string,
  ): Promise<{ desk?: ColabOneDramaDesk; photos: Record<string, string> }> {
    const db = await new Promise<IDBDatabase>((ok, fail) => {
      const req = indexedDB.open("colabone.short-drama." + scope, 1);
      req.onupgradeneeded = () => {
        req.result.createObjectStore("desk");
        req.result.createObjectStore("photos");
      };
      req.onsuccess = () => ok(req.result);
      req.onerror = () => fail(req.error);
    });
    this.db = db;
    return new Promise((ok, fail) => {
      const tx = db.transaction(["desk", "photos"]);
      const desk = tx.objectStore("desk").get("active");
      const photos: Record<string, string> = {};
      const cursor = tx.objectStore("photos").openCursor();
      cursor.onsuccess = () => {
        const c = cursor.result;
        if (c) {
          photos[String(c.key)] = c.value;
          c.continue();
        }
      };
      tx.oncomplete = () => ok({ desk: desk.result, photos });
      tx.onabort = () => fail(tx.error);
    });
  }
  async hasImported(sha256: string) {
    if (!this.db) throw new Error("本机存储不可用");
    const db = this.db;
    return new Promise<boolean>((ok, fail) => {
      const tx = db.transaction("desk");
      const receipt = tx.objectStore("desk").getKey("inbox." + sha256);
      tx.oncomplete = () => ok(receipt.result !== undefined);
      tx.onabort = () => fail(tx.error);
    });
  }
  async save(
    desk: ColabOneDramaDesk,
    photos: Record<string, string>,
    inboxHash?: string,
  ) {
    if (!this.db) throw new Error("本机存储不可用");
    const data = JSON.parse(JSON.stringify(desk));
    const photoSnap = { ...photos };
    const task = this.saveQueue.then(() =>
      this.writeTransaction(data, photoSnap, inboxHash),
    );
    this.saveQueue = task.catch(() => {});
    return task;
  }
  private async writeTransaction(
    data: ColabOneDramaDesk,
    photos: Record<string, string>,
    inboxHash?: string,
  ) {
    if (!this.db) throw new Error("本机存储不可用");
    const db = this.db;
    await new Promise<void>((ok, fail) => {
      const tx = db.transaction(["desk", "photos"], "readwrite");
      tx.oncomplete = () => ok();
      tx.onabort = () => fail(tx.error);
      // Keep every version restorable. A cancelled cast edit never goes to disk.
      const store = tx.objectStore("photos");
      const required = colabOneDramaPhotoKeys(data);
      const shelf = tx.objectStore("desk");
      shelf.put(data, "active");
      // Commit the receipt with the edit list and every photo. A later delete
      // only changes "active", while an aborted import remains retryable.
      if (inboxHash) shelf.add(true, "inbox." + inboxHash);
      const keys = store.getAllKeys();
      keys.onsuccess = () => {
        for (const id of keys.result) {
          if (!required.delete(String(id))) store.delete(id);
        }
        for (const id of required) {
          if (photos[id]) store.put(photos[id], id);
        }
      };
    });
  }
  async flush() {
    await this.saveQueue;
  }
  close() {
    const db = this.db;
    this.db = undefined;
    void this.saveQueue.finally(() => {
      db?.close();
    });
  }
}

export async function colabOneDramaPhoto(file: File) {
  if (
    !["image/jpeg", "image/png", "image/webp"].includes(file.type) ||
    file.size > 24 * 1024 * 1024
  )
    throw new Error("请选择 24 MB 以内的 JPG、PNG 或 WebP 图片。");
  const image = new Image();
  const url = URL.createObjectURL(file);
  try {
    image.src = url;
    await image.decode();
    const scale = Math.min(
      1,
      2048 / Math.max(image.naturalWidth, image.naturalHeight),
    );
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
    return { id: colabOneDramaId(), url: canvas.toDataURL("image/jpeg", 0.94) };
  } finally {
    URL.revokeObjectURL(url);
  }
}

// Rasterize with local system or loaded custom fonts, so CJK text works on minimal GPU images.
export function colabOneDramaCard(
  text: string,
  format: "9:16" | "16:9",
  hd = false,
  cardStyle?: ColabOneDramaCardStyle,
  subtitleStyle?: ColabOneDramaSubtitleStyle,
) {
  const canvas = document.createElement("canvas");
  const short = hd ? 1080 : 768,
    long = hd ? 1920 : 1344;
  canvas.width = format === "9:16" ? short : long;
  canvas.height = format === "9:16" ? long : short;
  const ctx = canvas.getContext("2d")!;
  const w = canvas.width,
    h = canvas.height;
  const follow = cardStyle ? cardStyle.followSubtitle : false;
  const bgColor = cardStyle?.bgColor || "#101116";
  const textColor =
    follow && subtitleStyle
      ? subtitleStyle.primaryColor
      : cardStyle?.textColor || "#FFFFFF";
  const fontFamily =
    follow && subtitleStyle
      ? colabOneDramaResolveCssFont(subtitleStyle)
      : cardStyle
        ? colabOneDramaResolveCssFont({
            fontId: cardStyle.fontId,
            customFontName: cardStyle.customFontName,
          })
        : "sans-serif";
  const fontScale = Math.max(0.6, Math.min(1.6, cardStyle?.fontScale ?? 1.0));
  const outlineColor =
    follow && subtitleStyle
      ? subtitleStyle.outlineColor
      : cardStyle?.outlineColor || "#000000";
  const outlineWidth =
    follow && subtitleStyle
      ? subtitleStyle.outlineWidth
      : cardStyle?.outlineWidth ?? 0;
  const align = cardStyle?.align ?? "center";

  ctx.fillStyle = bgColor;
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = textColor;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const weight = follow && subtitleStyle ? (subtitleStyle.bold ? "700" : "500") : "600";
  let size = Math.round((hd ? 79 : 56) * fontScale),
    lines: string[] = [];
  do {
    ctx.font = `${weight} ${size}px ${fontFamily}`;
    lines = [];
    for (const row of text.trim().split("\n")) {
      let line = "";
      for (const c of row) {
        if (ctx.measureText(line + c).width > w * 0.84) {
          lines.push(line);
          line = "";
        }
        line += c;
      }
      lines.push(line);
    }
    // A manual or automatic line break can put an internal comma at an edge.
    lines = lines.map(colabOneDramaSubtitleText).filter(Boolean);
    const maxTextHeight = align === "lower" ? h * 0.48 : h * 0.86;
    if (lines.length * size * 1.6 < maxTextHeight) break;
    size -= 2;
  } while (size > 12);
  const anchorY = align === "lower" ? h * 0.72 : h / 2;
  const strokePx = outlineWidth > 0 ? outlineWidth * (hd ? 1.5 : 1.0) : 0;
  if (strokePx > 0) {
    ctx.strokeStyle = outlineColor;
    ctx.lineWidth = strokePx * 2;
    ctx.lineJoin = "round";
  }
  lines.forEach((line, i) => {
    const y = anchorY + (i - (lines.length - 1) / 2) * size * 1.6;
    if (strokePx > 0) ctx.strokeText(line, w / 2, y);
    ctx.fillText(line, w / 2, y);
  });
  return canvas.toDataURL("image/png");
}
