import { describe, expect, it } from "vitest";

import { sentryOptions } from "./sentry";

describe("sentryOptions", () => {
  it("keeps Sentry off without a DSN", () => {
    expect(sentryOptions({})).toBeNull();
    expect(sentryOptions({ dsn: "" })).toBeNull();
  });

  it("sends no customer data", () => {
    expect(
      sentryOptions({
        dsn: "https://key@sentry.example/1",
        environment: "demo",
        release: "0.7.0",
        tracesSampleRate: "0.2",
      }),
    ).toEqual({
      dsn: "https://key@sentry.example/1",
      environment: "demo",
      release: "shp-grape@0.7.0",
      tracesSampleRate: 0.2,
      dataCollection: {
        userInfo: false,
        cookies: false,
        httpBodies: [],
        urlQueryParams: false,
        stackFrameVariables: false,
      },
    });
  });

  it.each([undefined, "", "abc", "2", "-1"])("uses a default sample rate for %s", (rate) => {
    expect(sentryOptions({ dsn: "d", tracesSampleRate: rate })?.tracesSampleRate).toBe(0.1);
  });

  it("accepts zero to turn tracing off", () => {
    expect(sentryOptions({ dsn: "d", tracesSampleRate: "0" })?.tracesSampleRate).toBe(0);
  });

  it("defaults the environment and leaves out an unknown release", () => {
    expect(sentryOptions({ dsn: "d" })).toMatchObject({
      environment: "development",
      release: undefined,
    });
  });
});
