/** @file Normalized OCR rectangles shared by preview editing and project settings. */
/** Create an independent mask that includes the whole page and excludes nothing. */
export function emptyPageMask() {
  return { include: [], exclude: [] }
}

/** Create independent shared-mask and page-override settings. */
export function emptyOcrMasks() {
  return { default_mask: emptyPageMask(), pages: {} }
}

/** Reject malformed saved geometry instead of changing which text is included. */
function rectangle(value) {
  if (!value || !['x0', 'y0', 'x1', 'y1'].every(
    (key) => Number.isFinite(value[key]) && value[key] >= 0 && value[key] <= 1,
  ) || value.x1 <= value.x0 || value.y1 <= value.y0) return null
  return { x0: value.x0, y0: value.y0, x1: value.x1, y1: value.y1 }
}

/** Normalize saved rectangles and migrate a legacy single inclusion to a region list. */
function pageMask(value) {
  const includes = Array.isArray(value?.include) ? value.include : value?.include ? [value.include] : []
  return {
    include: includes.map(rectangle).filter(Boolean).slice(0, 200),
    exclude: Array.isArray(value?.exclude) ? value.exclude.map(rectangle).filter(Boolean).slice(0, 200) : [],
  }
}

/** Return independent, bounded geometry when loading browser settings. */
export function normalizeOcrMasks(value) {
  const pages = {}
  for (const [key, mask] of Object.entries(value?.pages || {})) {
    if (/^[1-9]\d*$/.test(key) && Number.isSafeInteger(Number(key))) pages[key] = pageMask(mask)
  }
  return { default_mask: pageMask(value?.default_mask), pages }
}

/** Preview coordinates come from the rendered image, independently of zoom and DPI. */
export function normalizedPointer(event, bounds) {
  return {
    x: Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width)),
    y: Math.max(0, Math.min(1, (event.clientY - bounds.top) / bounds.height)),
  }
}
