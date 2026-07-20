import type { TimeRange } from "./types";

const CHINA_STANDARD_TIME_OFFSET_MS = 8 * 60 * 60 * 1_000;
const DAY_MS = 24 * 60 * 60 * 1_000;

export function latestCompletedChinaDaysRange(
  days = 7,
  now = new Date(),
): TimeRange {
  if (
    !Number.isSafeInteger(days) ||
    days < 1 ||
    days > 31 ||
    !Number.isFinite(now.getTime())
  ) {
    throw new RangeError(
      "days must be an integer between 1 and 31 and now must be valid",
    );
  }

  const chinaNow = new Date(now.getTime() + CHINA_STANDARD_TIME_OFFSET_MS);
  const nextBoundary =
    Date.UTC(
      chinaNow.getUTCFullYear(),
      chinaNow.getUTCMonth(),
      chinaNow.getUTCDate(),
    ) - CHINA_STANDARD_TIME_OFFSET_MS;

  return {
    from: new Date(nextBoundary - days * DAY_MS).toISOString(),
    timezone: "Asia/Shanghai",
    to: new Date(nextBoundary).toISOString(),
  };
}
