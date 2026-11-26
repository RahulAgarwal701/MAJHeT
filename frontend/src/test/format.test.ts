import { describe, expect, it } from "vitest";
import { csv, describeAction, fitTone, humanize, initials, timeAgo } from "../lib/format";

describe("format helpers", () => {
  it("humanizes and splits", () => {
    expect(humanize("pending_approval")).toBe("pending approval");
    expect(csv(" a, b ,,c ")).toEqual(["a", "b", "c"]);
    expect(initials("Priya Sharma")).toBe("PS");
    expect(initials("  ")).toBe("?");
  });
  it("tones fit scores", () => {
    expect([90, 60, 40, 10].map(fitTone)).toEqual(["great", "good", "fair", "low"]);
  });
  it("formats relative time", () => {
    const now = Date.parse("2026-11-27T12:00:00Z");
    expect(timeAgo("2026-11-27T11:59:30Z", now)).toBe("just now");
    expect(timeAgo("2026-11-27T11:30:00Z", now)).toBe("30m ago");
    expect(timeAgo("2026-11-27T09:00:00Z", now)).toBe("3h ago");
    expect(timeAgo("2026-11-25T12:00:00Z", now)).toBe("2d ago");
    expect(timeAgo(null)).toBe("");
  });
  it("describes audit actions", () => {
    expect(describeAction("approval.approved")).toBe("You approved an item");
    expect(describeAction("agent.find_jobs")).toBe("Ran find jobs");
    expect(describeAction("something_new")).toBe("something new");
  });
});
