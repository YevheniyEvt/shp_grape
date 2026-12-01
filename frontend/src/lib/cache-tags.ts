/** Tags of cached API reads; Django names the same ones in `apps/core/revalidation.py`. */
export const CATALOG_TAG = "catalog";
export const CONTENT_TAG = "content";

export const CACHE_TAGS: readonly string[] = [CATALOG_TAG, CONTENT_TAG];
