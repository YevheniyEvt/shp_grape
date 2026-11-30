import { afterEach, describe, expect, it, vi } from "vitest";

const init = vi.fn();
const captureException = vi.fn();
vi.mock("@sentry/nextjs", () => ({ init, captureException }));

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
  init.mockClear();
  captureException.mockClear();
});

describe("browser Sentry", () => {
  it("does nothing without a DSN", async () => {
    vi.stubEnv("NEXT_PUBLIC_SENTRY_DSN", "");
    const client = await import("./sentry-client");
    expect(client.loadSentry()).toBeNull();
    client.captureException(new Error("x"));
    expect(init).not.toHaveBeenCalled();
  });

  it("loads the SDK once and reports errors", async () => {
    vi.stubEnv("NEXT_PUBLIC_SENTRY_DSN", "https://key@sentry.example/1");
    const client = await import("./sentry-client");
    const error = new Error("boom");
    client.captureException(error);
    await client.loadSentry();
    await client.loadSentry();
    expect(init).toHaveBeenCalledOnce();
    expect(init.mock.calls[0][0]).toMatchObject({ dsn: "https://key@sentry.example/1" });
    expect(captureException).toHaveBeenCalledWith(error);
  });
});
