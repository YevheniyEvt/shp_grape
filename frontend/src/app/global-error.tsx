"use client";

import { useEffect } from "react";

import { captureException } from "@/lib/sentry-client";

/**
 * Last-resort error page, used when the root layout itself fails. It replaces the whole
 * document, so it has no translations, styles or fonts of the site: the text is in both
 * languages and the colours are inline.
 */
export default function GlobalError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    captureException(error);
  }, [error]);

  return (
    <html lang="uk">
      <body
        style={{
          margin: 0,
          minHeight: "100vh",
          display: "grid",
          placeItems: "center",
          background: "#faf7f0",
          color: "#2b2233",
          fontFamily: "system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
        }}
      >
        <title>Помилка · Error</title>
        <main style={{ maxWidth: 520, padding: 24 }}>
          <p style={{ color: "#6b2d7b", fontWeight: 600 }}>500</p>
          <h1 style={{ fontSize: 28, margin: "8px 0" }}>Щось пішло не так</h1>
          <p>Ми вже знаємо про проблему. Спробуйте ще раз за хвилину.</p>
          <p style={{ color: "#6e6473" }}>
            Something went wrong. We already know about it — please try again in a minute.
          </p>
          <button
            type="button"
            onClick={() => retry()}
            style={{
              marginTop: 12,
              padding: "10px 18px",
              border: 0,
              borderRadius: 8,
              background: "#6b2d7b",
              color: "#fff",
              fontSize: 15,
              cursor: "pointer",
            }}
          >
            Спробувати ще раз · Try again
          </button>
        </main>
      </body>
    </html>
  );
}
