import type { MetadataRoute } from "next";

/** Web app manifest: name, colours and icons for "Add to home screen". */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Виноградник — живці та саджанці",
    short_name: "Виноградник",
    description: "Живці та саджанці столових сортів винограду.",
    lang: "uk",
    start_url: "/",
    display: "standalone",
    background_color: "#faf7f0",
    theme_color: "#6b2d7b",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
