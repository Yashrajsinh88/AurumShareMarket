import { describe, expect, it } from "vitest";

import { apiErrorMessage } from "./api";

describe("API error formatting", () => {
  it("formats FastAPI validation arrays as readable text", () => {
    expect(apiErrorMessage({ detail: [{ loc: ["body", "email"], msg: "value is not a valid email address" }] })).toBe(
      "value is not a valid email address",
    );
  });

  it("preserves normal problem details", () => {
    expect(apiErrorMessage({ detail: "session expired" })).toBe("session expired");
  });
});
