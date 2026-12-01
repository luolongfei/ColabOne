export interface ColabOneWorkflowShareDetailRequest {
  readonly shareId: string;
  readonly generation: number;
  readonly channel: string;
  readonly sequence: number;
}

// A detail view can be left and reopened while its requests are still running.
// Each request belongs to one visit, and only the latest request on a channel
// may update that visit. Mutations invalidate older reads before they start.
export class ColabOneWorkflowShareDetailScope {
  private shareId = "";
  private generation = 0;
  private sequence = 0;
  private pending = new Map<string, ColabOneWorkflowShareDetailRequest>();

  reset(shareId = ""): void {
    this.shareId = shareId.trim();
    this.generation += 1;
    this.pending.clear();
  }

  begin(channel: string): ColabOneWorkflowShareDetailRequest | null {
    if (!this.shareId) return null;
    const request = {
      shareId: this.shareId,
      generation: this.generation,
      channel,
      sequence: ++this.sequence,
    };
    this.pending.set(channel, request);
    return request;
  }

  beginRead(): ColabOneWorkflowShareDetailRequest | null {
    return this.hasPending("mutation") ? null : this.begin("detail");
  }

  beginMutation(): ColabOneWorkflowShareDetailRequest | null {
    if (this.hasPending("mutation")) return null;
    this.invalidate("detail");
    return this.begin("mutation");
  }

  invalidate(channel: string): void {
    this.pending.delete(channel);
  }

  hasPending(channel: string): boolean {
    return this.pending.has(channel);
  }

  isCurrent(request: ColabOneWorkflowShareDetailRequest | null): boolean {
    return Boolean(
      request &&
      request.shareId === this.shareId &&
      request.generation === this.generation &&
      this.pending.get(request.channel)?.sequence === request.sequence,
    );
  }

  finish(request: ColabOneWorkflowShareDetailRequest | null): boolean {
    if (!request || !this.isCurrent(request)) return false;
    this.pending.delete(request.channel);
    return true;
  }
}

export function colabOneCanManageWorkflowShare(
  share: { status: ColabOneWorkflowShareStatus } | null | undefined,
): boolean {
  // "used" and "expired" describe link redemption, not existing sessions.
  return Boolean(share && share.status !== "revoked");
}
import type { ColabOneWorkflowShareStatus } from "./colabOneWorkflowShare";
