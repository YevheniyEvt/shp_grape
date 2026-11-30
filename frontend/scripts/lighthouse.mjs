/**
 * Lighthouse audit of the key pages in mobile mode (stage 7 acceptance: every score ≥ 90).
 *
 * Usage: build and start the site (`npx next build && npx next start -p 3100`, API running),
 * then `npm run lighthouse [-- http://localhost:3100]`. Reports go to `lighthouse-reports/`.
 * Uses the Chromium installed by Playwright, or CHROME_PATH.
 *
 * Build with `NEXT_PUBLIC_SITE_INDEXING=true` to audit SEO as in production (the demo is
 * closed to search engines on purpose). Each page runs `LIGHTHOUSE_RUNS` times (default 3) and
 * the median run is reported, as Lighthouse recommends: single simulated runs vary by ±5 points. The user agent carries `Chrome-Lighthouse`, as it did
 * before Lighthouse 13: Next.js serves crawlers metadata in `<head>` instead of streaming it.
 */

import { mkdir, writeFile } from "node:fs/promises";

import { chromium } from "@playwright/test";
import * as chromeLauncher from "chrome-launcher";
import lighthouse from "lighthouse";
import { computeMedianRun } from "lighthouse/core/lib/median-run.js";
import { userAgents } from "lighthouse/core/config/constants.js";

const base = (process.argv[2] ?? "http://localhost:3100").replace(/\/+$/, "");
const pages = { home: "/", catalog: "/catalog", variety: "/catalog/rankovyi-ametyst" };
const categories = ["performance", "accessibility", "best-practices", "seo"];
const THRESHOLD = 90;
const RUNS = Number(process.env.LIGHTHOUSE_RUNS ?? 3);

const chrome = await chromeLauncher.launch({
  chromePath: process.env.CHROME_PATH ?? chromium.executablePath(),
  chromeFlags: ["--headless=new"],
});
await mkdir("lighthouse-reports", { recursive: true });

let failed = false;
try {
  for (const [name, path] of Object.entries(pages)) {
    const runs = [];
    for (let run = 0; run < RUNS; run++) {
      runs.push(
        await lighthouse(`${base}${path}`, {
          port: chrome.port,
          output: "html",
          onlyCategories: categories,
          logLevel: "error",
          emulatedUserAgent: `${userAgents.mobile} Chrome-Lighthouse`,
        }),
      );
    }
    const median = computeMedianRun(runs.map((run) => run.lhr));
    const result = runs.find((run) => run.lhr === median) ?? runs[0];
    await writeFile(`lighthouse-reports/${name}.html`, result.report);
    await writeFile(`lighthouse-reports/${name}.json`, JSON.stringify(result.lhr));
    const perf = runs.map((run) => Math.round((run.lhr.categories.performance.score ?? 0) * 100));
    const scores = categories.map((id) => {
      const score = Math.round((result.lhr.categories[id].score ?? 0) * 100);
      if (score < THRESHOLD) failed = true;
      return `${id} ${score}`;
    });
    console.log(`${name.padEnd(8)} ${scores.join(" · ")}  (performance runs: ${perf.join(", ")})`);
    const lcp = result.lhr.audits["largest-contentful-paint-element"]?.details?.items ?? [];
    const node = lcp[0]?.items?.[0]?.node?.snippet;
    const phases = (lcp[1]?.items ?? []).map(
      (item) => `${item.phase} ${Math.round(item.timing)}ms`,
    );
    if (node) console.log(`    LCP element: ${node.slice(0, 140)}`);
    if (phases.length) console.log(`    LCP phases: ${phases.join(", ")}`);
    for (const audit of Object.values(result.lhr.audits)) {
      if (audit.score !== null && audit.score < 0.9 && audit.scoreDisplayMode !== "informative") {
        console.log(`    - ${audit.id}: ${audit.displayValue ?? audit.title}`);
      }
    }
  }
} finally {
  await chrome.kill();
}
process.exitCode = failed ? 1 : 0;
