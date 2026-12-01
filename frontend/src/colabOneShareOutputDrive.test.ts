import { describe, expect, it } from "vitest";
import {
  colabOneShareAlbumCanExportToDrive,
  colabOneShareOutputCanExportToDrive,
} from "./colabOneShareOutputDrive";

describe("workflow share output Drive export policy", () => {
  it("allows local API works while the GPU is stopped without enabling remote works", () => {
    const policy = {
      runtimeReady: false,
      runtimeExportReady: false,
      localAPIExportReady: true,
      paused: false,
    };
    expect(colabOneShareOutputCanExportToDrive("local_api", policy)).toBe(true);
    expect(colabOneShareOutputCanExportToDrive("runtime", policy)).toBe(false);
    expect(colabOneShareOutputCanExportToDrive(undefined, policy)).toBe(false);
    expect(colabOneShareOutputCanExportToDrive("drive", policy)).toBe(false);
  });

  it("requires direct Drive authorization for local API works even with a mounted GPU Drive", () => {
    const policy = {
      runtimeReady: true,
      runtimeExportReady: true,
      localAPIExportReady: false,
      paused: false,
    };
    expect(colabOneShareOutputCanExportToDrive("local_api", policy)).toBe(
      false,
    );
    expect(colabOneShareOutputCanExportToDrive("runtime", policy)).toBe(true);
    expect(colabOneShareOutputCanExportToDrive(undefined, policy)).toBe(true);
  });

  it("fails closed on paused shares and stale remote readiness", () => {
    const policy = {
      runtimeReady: false,
      runtimeExportReady: true,
      localAPIExportReady: true,
      paused: false,
    };
    expect(colabOneShareOutputCanExportToDrive("runtime", policy)).toBe(false);
    expect(
      colabOneShareOutputCanExportToDrive("local_api", {
        ...policy,
        paused: true,
      }),
    ).toBe(false);
    expect(
      colabOneShareOutputCanExportToDrive("runtime", {
        ...policy,
        runtimeReady: true,
        paused: true,
      }),
    ).toBe(false);
  });

  it("exports a local API album offline and requires both capabilities for a mixed pending album", () => {
    const policy = {
      runtimeReady: false,
      runtimeExportReady: false,
      localAPIExportReady: true,
      paused: false,
    };
    expect(colabOneShareAlbumCanExportToDrive([], policy)).toBe(false);
    expect(
      colabOneShareAlbumCanExportToDrive(
        [{ storage: "local_api" }, { storage: "local_api" }],
        policy,
      ),
    ).toBe(true);
    const mixed = [{ storage: "local_api" }, { storage: "runtime" }];
    expect(colabOneShareAlbumCanExportToDrive(mixed, policy)).toBe(false);
    expect(
      colabOneShareAlbumCanExportToDrive(mixed, {
        ...policy,
        runtimeReady: true,
        runtimeExportReady: true,
      }),
    ).toBe(true);
  });
});
