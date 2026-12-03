/** Rectangle creation, selection, moving, and corner resizing in page coordinates. */
import { computed, ref, watch } from 'vue'
import { emptyPageMask, normalizeOcrMasks, normalizedPointer } from '../ocrMasks'

export function useOcrMaskEditor({ masks, pageNumber, disabled, update }) {
  const scope = ref('all')
  const tool = ref('select')
  const selection = ref(null)
  const draft = ref(null)
  let gesture = null
  const hasPageOverride = computed(() => Object.hasOwn(masks.value.pages, pageNumber.value))
  const currentMask = computed(() => draft.value || (
    scope.value === 'all' ? masks.value.default_mask
      : masks.value.pages[pageNumber.value] || masks.value.default_mask
  ))
  const selectedRectangle = computed(() => selection.value?.kind === 'include'
    ? currentMask.value.include : currentMask.value.exclude[selection.value?.index])

  /** Commit immutable masks; a page edit snapshots the whole effective mask. */
  function commit(mask) {
    const next = normalizeOcrMasks(masks.value)
    if (scope.value === 'all') next.default_mask = mask
    else next.pages[pageNumber.value] = mask
    update(next)
  }

  function cancel() {
    gesture = null
    draft.value = null
  }

  watch([scope, tool, pageNumber, disabled], () => {
    cancel()
    selection.value = null
  })
  watch(masks, () => {
    cancel()
    if (!selectedRectangle.value) selection.value = null
  })

  function resetScope() {
    if (disabled.value) return
    commit(emptyPageMask())
    selection.value = null
  }

  function inheritSharedMask() {
    if (disabled.value) return
    const next = normalizeOcrMasks(masks.value)
    delete next.pages[pageNumber.value]
    update(next)
    selection.value = null
  }

  function removeSelected() {
    if (disabled.value || !selection.value) return
    const mask = normalizeOcrMasks({ default_mask: currentMask.value }).default_mask
    if (selection.value.kind === 'include') mask.include = null
    else mask.exclude.splice(selection.value.index, 1)
    commit(mask)
    selection.value = null
  }

  function pointerDown(event, kind = null, index = null, corner = null) {
    if (disabled.value || event.button !== 0 || !event.isPrimary) return
    const svg = event.currentTarget.ownerSVGElement || event.currentTarget
    const bounds = svg.getBoundingClientRect()
    if (!bounds.width || !bounds.height) return
    const start = normalizedPointer(event, bounds)
    const mask = normalizeOcrMasks({ default_mask: currentMask.value }).default_mask
    let action
    if (tool.value === 'select') {
      selection.value = kind ? { kind, index } : null
      if (!kind) return
      action = corner ? 'resize' : 'move'
    } else {
      kind = tool.value
      if (kind === 'exclude' && mask.exclude.length >= 200) return
      index = kind === 'exclude' ? mask.exclude.length : null
      selection.value = { kind, index }
      action = 'draw'
    }
    const original = kind === 'include' ? mask.include : mask.exclude[index]
    gesture = { start, bounds, mask, kind, index, corner, original, action, pointerId: event.pointerId }
    svg.focus?.({ preventScroll: true })
    svg.setPointerCapture(event.pointerId)
    event.preventDefault()
  }

  function pointerMove(event) {
    if (!gesture || gesture.pointerId !== event.pointerId) return
    const { start, bounds, mask, kind, index, corner, original, action } = gesture
    const point = normalizedPointer(event, bounds)
    let rect
    if (action === 'draw') {
      rect = { x0: Math.min(start.x, point.x), y0: Math.min(start.y, point.y),
        x1: Math.max(start.x, point.x), y1: Math.max(start.y, point.y) }
    } else if (action === 'move') {
      const dx = Math.max(-original.x0, Math.min(1 - original.x1, point.x - start.x))
      const dy = Math.max(-original.y0, Math.min(1 - original.y1, point.y - start.y))
      rect = { x0: original.x0 + dx, x1: original.x1 + dx,
        y0: original.y0 + dy, y1: original.y1 + dy }
    } else {
      const oppositeX = corner.includes('w') ? original.x1 : original.x0
      const oppositeY = corner.includes('n') ? original.y1 : original.y0
      rect = { x0: Math.min(point.x, oppositeX), x1: Math.max(point.x, oppositeX),
        y0: Math.min(point.y, oppositeY), y1: Math.max(point.y, oppositeY) }
    }
    const next = { include: mask.include && { ...mask.include }, exclude: mask.exclude.map(r => ({ ...r })) }
    if (kind === 'include') next.include = rect
    else next.exclude[index] = rect
    draft.value = next
  }

  function pointerUp(event) {
    if (!gesture || gesture.pointerId !== event.pointerId) return
    const point = normalizedPointer(event, gesture.bounds)
    if (!draft.value && point.x === gesture.start.x && point.y === gesture.start.y) {
      cancel()
      return
    }
    pointerMove(event)
    const rect = selectedRectangle.value
    const valid = rect && rect.x1 - rect.x0 > 0.002 && rect.y1 - rect.y0 > 0.002
    if (draft.value && valid) commit(draft.value)
    cancel()
  }

  /** The even-odd path shades the page outside the inclusion rectangle. */
  const inclusionShade = computed(() => {
    const r = currentMask.value.include
    return r ? `M0 0H1V1H0Z M${r.x0} ${r.y0}H${r.x1}V${r.y1}H${r.x0}Z` : ''
  })

  return { scope, tool, selection, currentMask, selectedRectangle, hasPageOverride,
    inclusionShade, resetScope, inheritSharedMask, removeSelected, cancel,
    pointerDown, pointerMove, pointerUp }
}
