import { describe, expect, it } from "vitest";
import {
  COLABONE_DRAMA_PRO_MIN_WIDTH,
  colabOneDramaDrawerWidth,
  parseColabOneDramaLayout,
  readColabOneDramaLayout,
  resolveColabOneDramaLayout,
  saveColabOneDramaLayout,
} from "./colabOneDramaLayout";
import { COLABONE_STORAGE_KEYS } from "./storage";

describe("ColabOne Short Drama dual-mode layout persistence", () => {
  it("defaults to standard mode on first entry and ignores unknown values", () => {
    const store = new Map<string, string>();
    const fakeStorage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, v);
      },
    };
    expect(readColabOneDramaLayout(fakeStorage)).toBe("standard");
    store.set(COLABONE_STORAGE_KEYS.shortDramaLayout, "unexpected");
    expect(readColabOneDramaLayout(fakeStorage)).toBe("standard");
    expect(parseColabOneDramaLayout("pro")).toBe("pro");
    expect(parseColabOneDramaLayout(null)).toBe("standard");
  });

  it("remembers the user's chosen layout across entries", () => {
    const store = new Map<string, string>();
    const fakeStorage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => {
        store.set(k, v);
      },
    };
    saveColabOneDramaLayout("pro", fakeStorage);
    expect(store.get(COLABONE_STORAGE_KEYS.shortDramaLayout)).toBe("pro");
    expect(readColabOneDramaLayout(fakeStorage)).toBe("pro");

    saveColabOneDramaLayout("standard", fakeStorage);
    expect(readColabOneDramaLayout(fakeStorage)).toBe("standard");
  });

  it("falls back visually to standard below 960px without altering the saved pro preference", () => {
    expect(
      resolveColabOneDramaLayout("pro", COLABONE_DRAMA_PRO_MIN_WIDTH - 1),
    ).toBe("standard");
    expect(
      resolveColabOneDramaLayout("pro", COLABONE_DRAMA_PRO_MIN_WIDTH),
    ).toBe("pro");
    expect(resolveColabOneDramaLayout("standard", 1600)).toBe("standard");
  });

  it("expands the drawer width smoothly in pro mode and keeps 1160px in standard mode", () => {
    expect(colabOneDramaDrawerWidth("standard")).toBe("min(1160px, 100vw)");
    expect(colabOneDramaDrawerWidth("pro")).toBe("min(1440px, 96vw)");
  });
});
