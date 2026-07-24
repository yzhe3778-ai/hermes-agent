import { describe, expect, it } from "vitest";

import {
  canTransitionCollectionJob,
  canTransitionReplyAction,
  canTransitionReplyDraft,
  isRetryableReplyAction,
  isTerminalReplyAction,
} from "./states";
import { isDouyinLeadErrorCode } from "./errors";

describe("douyin lead state contracts", () => {
  it("allows only declared collection job transitions", () => {
    expect(canTransitionCollectionJob("draft", "queued")).toBe(true);
    expect(canTransitionCollectionJob("running", "paused")).toBe(true);
    expect(canTransitionCollectionJob("paused", "queued")).toBe(true);
    expect(canTransitionCollectionJob("completed", "running")).toBe(false);
    expect(canTransitionCollectionJob("cancelled", "queued")).toBe(false);
  });

  it("never treats an ambiguous dispatched action as retryable", () => {
    expect(canTransitionReplyAction("dispatched", "approved")).toBe(false);
    expect(canTransitionReplyAction("dispatched", "verified")).toBe(true);
    expect(canTransitionReplyAction("dispatched", "unknown")).toBe(true);
    expect(isTerminalReplyAction("unknown")).toBe(true);
    expect(isRetryableReplyAction("unknown")).toBe(false);
    expect(canTransitionReplyAction("unknown", "verified")).toBe(true);
    expect(isRetryableReplyAction("verification_failed")).toBe(false);
    expect(isRetryableReplyAction("pending_approval")).toBe(true);
  });

  it("keeps draft content review separate from external reply actions", () => {
    expect(canTransitionReplyDraft("needs_review", "approved")).toBe(true);
    expect(canTransitionReplyDraft("needs_review", "rejected")).toBe(true);
    expect(canTransitionReplyDraft("approved", "superseded")).toBe(true);
    expect(canTransitionReplyDraft("approved", "dispatched" as never)).toBe(
      false,
    );
    expect(canTransitionReplyDraft("superseded", "approved")).toBe(false);
  });
});

describe("douyin lead error contracts", () => {
  it("recognizes stable workflow error codes", () => {
    expect(isDouyinLeadErrorCode("COLLECTOR_UNAVAILABLE")).toBe(true);
    expect(isDouyinLeadErrorCode("COLLECTOR_BROWSER_BUSY")).toBe(true);
    expect(isDouyinLeadErrorCode("COLLECTOR_RECOVERY_REQUIRED")).toBe(true);
    expect(isDouyinLeadErrorCode("LIVE_ROOM_NOT_READY")).toBe(true);
    expect(isDouyinLeadErrorCode("ACTION_ALREADY_DISPATCHED")).toBe(true);
    expect(isDouyinLeadErrorCode("ANALYSIS_INCOMPLETE")).toBe(true);
    expect(isDouyinLeadErrorCode("ANALYSIS_VERSION_MISMATCH")).toBe(true);
    expect(isDouyinLeadErrorCode("COMPARISON_NOT_ELIGIBLE")).toBe(true);
    expect(isDouyinLeadErrorCode("EXPORT_EMPTY")).toBe(true);
    expect(isDouyinLeadErrorCode("EXPORT_COUNT_MISMATCH")).toBe(true);
    expect(isDouyinLeadErrorCode("EXPORT_PATH_UNAVAILABLE")).toBe(true);
    expect(isDouyinLeadErrorCode("EXPORT_FAILED")).toBe(true);
    expect(isDouyinLeadErrorCode("APPROVAL_REQUIRED")).toBe(true);
    expect(isDouyinLeadErrorCode("some upstream message")).toBe(false);
  });
});
