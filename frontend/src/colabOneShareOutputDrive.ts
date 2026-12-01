export interface ColabOneShareOutputDrivePolicy {
  runtimeReady: boolean;
  runtimeExportReady: boolean;
  localAPIExportReady: boolean;
  paused: boolean;
}

export function colabOneShareOutputCanExportToDrive(
  storage: string | undefined,
  policy: ColabOneShareOutputDrivePolicy,
): boolean {
  if (policy.paused || storage === "drive") return false;
  if (storage === "local_api") return policy.localAPIExportReady;
  return policy.runtimeReady && policy.runtimeExportReady;
}

export function colabOneShareAlbumCanExportToDrive(
  pending: readonly { storage?: string }[],
  policy: ColabOneShareOutputDrivePolicy,
): boolean {
  return (
    pending.length > 0 &&
    pending.every((item) =>
      colabOneShareOutputCanExportToDrive(item.storage, policy),
    )
  );
}
