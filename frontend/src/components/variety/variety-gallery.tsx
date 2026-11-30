"use client";

import { ExpandIcon } from "lucide-react";
import dynamic from "next/dynamic";
import { useState } from "react";

import { VarietyImage } from "@/components/catalog/variety-image";
import { useT } from "@/i18n/client";
import type { Photo } from "@/lib/api/catalog";
import { cn } from "@/lib/utils";

const PhotoLightbox = dynamic(() => import("./photo-lightbox"), { ssr: false });

/**
 * Large photo with a thumbnail strip; clicking the photo opens a lightbox
 * (swipe, zoom, full screen, counter, keyboard arrows and Escape).
 */
export function VarietyGallery({ photos, name }: { photos: Photo[]; name: string }) {
  const { t } = useT();
  const [current, setCurrent] = useState(0);
  const [open, setOpen] = useState(false);
  // Becomes true on the first open and stays, so the lightbox can animate its closing.
  const [opened, setOpened] = useState(false);

  if (!photos.length) {
    return <VarietyImage photo={null} className="aspect-4/3 w-full rounded-xl" />;
  }
  const photo = photos[current];

  return (
    <div className="grid gap-3">
      <button
        type="button"
        onClick={() => {
          setOpened(true);
          setOpen(true);
        }}
        className="group relative overflow-hidden rounded-xl bg-muted"
        aria-label={t("Open photo %(number)s of %(total)s", {
          number: current + 1,
          total: photos.length,
        })}
      >
        <VarietyImage
          photo={photo}
          rendition="medium"
          className="aspect-4/3 w-full"
          sizes="(min-width: 1024px) 50vw, 100vw"
          eager
        />
        <span className="absolute right-3 bottom-3 rounded-full bg-background/80 p-2 opacity-0 transition-opacity group-hover:opacity-100 print:hidden">
          <ExpandIcon className="size-4" aria-hidden="true" />
        </span>
      </button>

      {photos.length > 1 && (
        <ul
          className="flex gap-2 overflow-x-auto pb-1 print:hidden"
          aria-label={t("Photos of %(name)s", { name })}
        >
          {photos.map((item, index) => (
            <li key={item.id} className="shrink-0">
              <button
                type="button"
                onClick={() => setCurrent(index)}
                aria-current={index === current}
                aria-label={t("Show photo %(number)s", { number: index + 1 })}
                className={cn(
                  "block overflow-hidden rounded-md ring-2 ring-transparent transition",
                  index === current ? "ring-primary" : "opacity-70 hover:opacity-100",
                )}
              >
                <VarietyImage photo={item} className="h-16 w-20" sizes="80px" />
              </button>
            </li>
          ))}
        </ul>
      )}

      {/* The lightbox code is downloaded on the first open, not with the page. */}
      {opened && (
        <PhotoLightbox
          open={open}
          close={() => setOpen(false)}
          index={current}
          onView={setCurrent}
          photos={photos}
        />
      )}
    </div>
  );
}
