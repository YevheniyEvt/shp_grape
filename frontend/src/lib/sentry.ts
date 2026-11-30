/**
 * Sentry options shared by the server (`instrumentation.ts`) and the browser
 * (`instrumentation-client.ts`). Sentry stays off without `NEXT_PUBLIC_SENTRY_DSN`.
 *
 * No customer data is sent: no user info, cookies, request bodies or query strings
 * (checkout and form values never leave the page through Sentry).
 */

export type SentryEnv = {
  dsn?: string;
  environment?: string;
  release?: string;
  tracesSampleRate?: string;
};

export function sentryOptions(env: SentryEnv) {
  if (!env.dsn) return null;
  const rate = env.tracesSampleRate ? Number(env.tracesSampleRate) : Number.NaN;
  return {
    dsn: env.dsn,
    environment: env.environment || "development",
    release: env.release ? `shp-grape@${env.release}` : undefined,
    tracesSampleRate: Number.isFinite(rate) && rate >= 0 && rate <= 1 ? rate : 0.1,
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpBodies: [],
      urlQueryParams: false,
      stackFrameVariables: false,
    },
  };
}

/** The public Sentry settings baked into the build (`NEXT_PUBLIC_*`). */
export function publicSentryEnv(): SentryEnv {
  return {
    dsn: process.env.NEXT_PUBLIC_SENTRY_DSN,
    environment: process.env.NEXT_PUBLIC_SENTRY_ENVIRONMENT,
    release: process.env.NEXT_PUBLIC_APP_VERSION,
    tracesSampleRate: process.env.NEXT_PUBLIC_SENTRY_TRACES_SAMPLE_RATE,
  };
}
