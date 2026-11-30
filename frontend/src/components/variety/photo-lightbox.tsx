"use client";

import Lightbox from "yet-another-react-lightbox";
import Counter from "yet-another-react-lightbox/plugins/counter";
import Fullscreen from "yet-another-react-lightbox/plugins/fullscreen";
import Zoom from "yet-another-react-lightbox/plugins/zoom";
import "yet-another-react-lightbox/styles.css";
import "yet-another-react-lightbox/plugins/counter.css";

import { useT } from "@/i18n/client";
import type { Photo } from "@/lib/api/catalog";

/**
 * Full-screen photo viewer (swipe, zoom, full screen, counter, keyboard arrows and Escape).
 * Loaded on demand by `VarietyGallery`.
 */
export default function PhotoLightbox({
  open,
  close,
  index,
  onView,
  photos,
}: {
  open: boolean;
  close: () => void;
  index: number;
  onView: (index: number) => void;
  photos: Photo[];
}) {
  const { t } = useT();
  return (
    <Lightbox
      open={open}
      close={close}
      index={index}
      on={{ view: ({ index: viewed }) => onView(viewed) }}
      slides={photos.map((item) => ({
        src: item.large,
        alt: item.alt,
        width: item.width ?? undefined,
        height: item.height ?? undefined,
      }))}
      plugins={[Counter, Fullscreen, Zoom]}
      labels={{
        Previous: t("Previous"),
        Next: t("Next"),
        Close: t("Close"),
        "Zoom in": t("Zoom in"),
        "Zoom out": t("Zoom out"),
        "Enter Fullscreen": t("Full screen"),
        "Exit Fullscreen": t("Exit full screen"),
      }}
    />
  );
}
