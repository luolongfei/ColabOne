import {
  colabOneDramaOpenMotion,
  colabOneDramaCloseMotion,
} from "./colabOneDramaMotionUpload";
import { isColabOneDesktopRuntime } from "./api";
import { ColabOneDesktop, type ColabOneDramaInboxFile } from "./colabOneBridge";
import {
  COLABONE_DRAMA_FILE_BYTES,
  colabOneOpenDramaFile,
} from "./colabOneDramaFile";
import { colabOneKeepDramaCast } from "./colabOneDramaLibrary";
import type { ColabOneDramaStorage } from "./colabOneDramaStorage";
import {
  colabOneDramaFontDataValid,
  colabOneIsValidFontHeader,
} from "./colabOneDramaSubtitles";
import type { ColabOneDramaDesk } from "./colabOneShortDrama";

type Progress = (text: string) => void;

function decodeBase64FontData(url: string): Uint8Array {
  const comma = url.indexOf(",");
  if (comma < 0) throw new Error("工程中的字体文件已损坏。");
  let binary = "";
  try {
    binary = atob(url.slice(comma + 1));
  } catch {
    throw new Error("工程中的字体文件已损坏。");
  }
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export async function colabOneCheckDramaPhotos(
  photos: Record<string, string>,
  cancelled: () => boolean,
  progress?: Progress,
) {
  const urls = Object.values(photos);
  for (const [i, url] of urls.entries()) {
    if (cancelled()) return;
    if (url.startsWith("data:video/")) {
      progress?.("正在检查白模视频 · " + (i + 1) + "/" + urls.length);
      const clip = await colabOneDramaOpenMotion(url);
      colabOneDramaCloseMotion(clip);
      continue;
    }
    if (colabOneDramaFontDataValid(url)) {
      progress?.("正在检查工程字体 · " + (i + 1) + "/" + urls.length);
      const bytes = decodeBase64FontData(url);
      if (
        !colabOneIsValidFontHeader(bytes, "ttf") &&
        !colabOneIsValidFontHeader(bytes, "otf")
      ) {
        throw new Error("工程中的字体文件已损坏。");
      }
      continue;
    }
    progress?.("正在检查工程图片 · " + (i + 1) + "/" + urls.length);
    const image = new Image();
    image.src = url;
    await image.decode();
    if (!image.naturalWidth || !image.naturalHeight)
      throw new Error("工程中的图片已损坏。");
  }
}

async function readFile(
  file: ColabOneDramaInboxFile,
  cancelled: () => boolean,
  progress: Progress,
) {
  const { name, size, sha256 } = file;
  if (
    !Number.isSafeInteger(size) ||
    size < 1 ||
    size > COLABONE_DRAMA_FILE_BYTES ||
    !/^[0-9a-f]{64}$/.test(sha256)
  )
    throw new Error("工程文件信息无效。");
  const bytes = new Uint8Array(size);
  for (let offset = 0; offset < size;) {
    if (cancelled()) return;
    progress("正在导入本机工程 · " + Math.floor((offset / size) * 100) + "%");
    const part = atob(await ColabOneDesktop.dramaInboxChunk(name, offset));
    if (!part.length || offset + part.length > size)
      throw new Error("工程文件读取不完整。");
    for (let i = 0; i < part.length; i++) bytes[offset++] = part.charCodeAt(i);
  }
  if (cancelled()) return;
  progress("正在校验本机工程");
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  const hash = Array.from(new Uint8Array(digest), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
  if (hash !== sha256) throw new Error("工程文件在读取过程中发生变化。");
  return new Blob([bytes], { type: "application/json" });
}

// Run before enabling editing. Stage each merge separately and only publish it
// after IndexedDB commits, so one bad archive cannot undo the other imports.
export async function colabOneImportDramaInbox(
  props: { scope: string; share: boolean },
  db: Pick<ColabOneDramaStorage, "hasImported" | "save">,
  desk: ColabOneDramaDesk,
  photos: Record<string, string>,
  outputs: () => { id: string; task_id?: string }[],
  cancelled: () => boolean,
  progress: Progress,
) {
  const result = { added: 0, failed: 0, storageFull: false };
  if (props.share || props.scope !== "host" || !isColabOneDesktopRuntime())
    return result;
  const inbox = await ColabOneDesktop.dramaInbox();
  if (!inbox) return result;
  result.failed = inbox.skipped;
  for (const file of inbox.files) {
    if (cancelled()) break;
    try {
      if (await db.hasImported(file.sha256)) continue;
      const blob = await readFile(file, cancelled, progress);
      if (!blob || cancelled()) break;
      // Preserve the original ID to recognize a prior manual import. Only the
      // explicit "打开工程" action is allowed to create an independent copy.
      const next = await colabOneOpenDramaFile(blob, new Set(), outputs());
      await colabOneCheckDramaPhotos(next.photos, cancelled, progress);
      if (cancelled()) break;
      const { project } = next;
      if (desk.projects.some((item) => item.id === project.id)) {
        await db.save(desk, photos, file.sha256);
        continue;
      }
      const merged: ColabOneDramaDesk = {
        ...desk,
        current: project.id,
        projects: [project, ...desk.projects],
        library: [...desk.library],
        librarySeeded: true,
      };
      if (!desk.librarySeeded) {
        for (const previous of desk.projects)
          colabOneKeepDramaCast(merged, previous.roles);
      }
      colabOneKeepDramaCast(merged, project.roles);
      progress("正在保存本机工程");
      await db.save(merged, { ...photos, ...next.photos }, file.sha256);
      Object.assign(photos, next.photos);
      Object.assign(desk, merged);
      result.added++;
    } catch (e) {
      result.failed++;
      if (e instanceof DOMException && e.name === "QuotaExceededError")
        result.storageFull = true;
    }
  }
  return result;
}
