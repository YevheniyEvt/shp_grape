import * as Sentry from "@sentry/nextjs";

import { publicSentryEnv, sentryOptions } from "@/lib/sentry";

/** Server-side monitoring: starts Sentry once per server instance when a DSN is configured. */
export function register() {
  const options = sentryOptions(publicSentryEnv());
  if (options) Sentry.init(options);
}

/** Errors of Server Components, route handlers and the proxy. */
export const onRequestError = Sentry.captureRequestError;
