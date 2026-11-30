import { loadSentry } from "@/lib/sentry-client";

// Browser-side monitoring; the SDK is downloaded only when a DSN is configured.
void loadSentry();

/** Navigation timing for Sentry performance traces. */
export function onRouterTransitionStart(
  href: string,
  navigationType: "push" | "replace" | "traverse",
) {
  void loadSentry()?.then((Sentry) => Sentry.captureRouterTransitionStart(href, navigationType));
}
