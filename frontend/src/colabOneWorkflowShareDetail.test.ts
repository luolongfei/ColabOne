import { describe, expect, it } from "vitest";
import {
  ColabOneWorkflowShareDetailScope,
  colabOneCanManageWorkflowShare,
} from "./colabOneWorkflowShareDetail";
import type { ColabOneWorkflowShareStatus } from "./colabOneWorkflowShare";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: Error) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("workflow share detail request ownership", () => {
  it("does not install an old share's save or clear the current share's busy state", async () => {
    const scope = new ColabOneWorkflowShareDetailScope();
    const responseA = deferred<string>();
    const responseB = deferred<string>();
    let draft = "";
    let busy = false;
    const save = async (response: Promise<string>) => {
      const request = scope.beginMutation();
      if (!request) return;
      busy = true;
      try {
        const result = await response;
        if (scope.isCurrent(request)) draft = result;
      } finally {
        if (scope.finish(request)) busy = false;
      }
    };

    scope.reset("share-a");
    const saveA = save(responseA.promise);
    scope.reset("share-b");
    draft = "share-b-policy";
    const saveB = save(responseB.promise);
    responseA.resolve("share-a-policy");
    await saveA;
    expect(draft).toBe("share-b-policy");
    expect(busy).toBe(true);
    responseB.resolve("share-b-saved");
    await saveB;
    expect(draft).toBe("share-b-saved");
    expect(busy).toBe(false);
  });

  it("invalidates requests across close and reopen even when the share ID is unchanged", () => {
    const scope = new ColabOneWorkflowShareDetailScope();
    scope.reset("share-a");
    const save = scope.beginMutation();
    const preview = scope.begin("preview:output");
    scope.reset();
    expect(scope.beginRead()).toBeNull();
    scope.reset("share-b");
    scope.reset("share-a");
    const reopenedPreview = scope.begin("preview:output");
    expect(scope.isCurrent(save)).toBe(false);
    expect(scope.isCurrent(preview)).toBe(false);
    expect(scope.finish(preview)).toBe(false);
    expect(scope.isCurrent(reopenedPreview)).toBe(true);
  });

  it("does not let a polling response restore policy from before a mutation", async () => {
    const scope = new ColabOneWorkflowShareDetailScope();
    scope.reset("share-a");
    const response = deferred<string>();
    const read = scope.beginRead();
    let policy = "old";
    const polling = response.promise.then((result) => {
      if (scope.isCurrent(read)) policy = result;
      scope.finish(read);
    });
    const save = scope.beginMutation();
    expect(scope.beginRead()).toBeNull();
    expect(scope.beginMutation()).toBeNull();
    policy = "saved";
    scope.finish(save);
    const freshRead = scope.beginRead();
    response.resolve("old");
    await polling;
    expect(policy).toBe("saved");
    expect(scope.isCurrent(freshRead)).toBe(true);
  });

  it("permits polling again after a failed operation without retaining a mutation lock", async () => {
    const scope = new ColabOneWorkflowShareDetailScope();
    scope.reset("share-a");
    const response = deferred<void>();
    const request = scope.beginMutation();
    let error = "";
    const operation = response.promise
      .catch((err: Error) => {
        if (scope.isCurrent(request)) error = err.message;
      })
      .finally(() => scope.finish(request));
    response.reject(new Error("offline"));
    await operation;
    expect(error).toBe("offline");
    expect(scope.beginRead()).not.toBeNull();
  });

  it("keeps a retry's preview loading state when the older attempt settles", () => {
    const scope = new ColabOneWorkflowShareDetailScope();
    scope.reset("share-a");
    const oldPreview = scope.begin("preview:output-a");
    const otherPreview = scope.begin("preview:output-b");
    const retry = scope.begin("preview:output-a");
    expect(scope.isCurrent(oldPreview)).toBe(false);
    expect(scope.finish(oldPreview)).toBe(false);
    expect(scope.isCurrent(retry)).toBe(true);
    expect(scope.isCurrent(otherPreview)).toBe(true);
    scope.invalidate("preview:output-a");
    expect(scope.isCurrent(retry)).toBe(false);
    expect(scope.isCurrent(otherPreview)).toBe(true);
  });
});

describe("workflow share management eligibility", () => {
  it.each<ColabOneWorkflowShareStatus>(["active", "paused", "used", "expired"])(
    "allows policy changes and pause/resume for %s links with existing sessions",
    (status) => expect(colabOneCanManageWorkflowShare({ status })).toBe(true),
  );

  it("does not enable controls for missing or revoked shares", () => {
    expect(colabOneCanManageWorkflowShare(null)).toBe(false);
    expect(colabOneCanManageWorkflowShare(undefined)).toBe(false);
    expect(colabOneCanManageWorkflowShare({ status: "revoked" })).toBe(false);
  });
});
