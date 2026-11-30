/**
 * Browser Sentry, loaded only when a DSN is configured.
 *
 * `@sentry/nextjs` is large; importing it statically would add it to every page even with
 * Sentry turned off. The DSN is inlined at build time, so without one the SDK chunk is never
 * requested.
 */

import { publicSentryEnv, sentryOptions } from "./sentry";

type SentrySdk = typeof import("@sentry/nextjs");

let sdk: Promise<SentrySdk> | null = null;

/** Start Sentry on first use; null when it is turned off. */
export function loadSentry(): Promise<SentrySdk> | null {
  const options = sentryOptions(publicSentryEnv());
  if (!options) return null;
  sdk ??= import("@sentry/nextjs").then((Sentry) => {
    Sentry.init(options);
    return Sentry;
  });
  return sdk;
}

export function captureException(error: unknown): void {
  void loadSentry()?.then((Sentry) => Sentry.captureException(error));
}
