/** Edit explicit text regions, exclusions, and their recorded reading order. */
import { computed, ref, watch } from 'vue'
import { emptyPageMask, normalizeOcrMasks, normalizedPointer } from '../ocrMasks'

export function useOcrMaskEditor({ masks, pageNumber, disabled, update }) {
  const scope = ref('all')
  const tool = ref('select')
  const selection = ref(null)
  const draft = ref(null)
  const recording = ref(false)
  const recordedOrder = ref([])
  let gesture = null
  const hasPageOverride = computed(() => Object.hasOwn(masks.value.pages, pageNumber.value))
  const currentMask = computed(() => draft.value || (
    scope.value === 'all' ? masks.value.default_mask
      : masks.value.pages[pageNumber.value] || masks.value.default_mask
  ))
  const selectedRectangle = computed(() => currentMask.value[selection.value?.kind]?.[selection.value?.index])
  const canFinishRecording = computed(() => recording.value
    && recordedOrder.value.length === currentMask.value.include.length)

  /** The inclusion array itself stores reading order, without fragile separate indices. */
  function commit(mask) {
    const next = normalizeOcrMasks(masks.value)
    if (scope.value === 'all') next.default_mask = mask
    else next.pages[pageNumber.value] = mask
    update(next)
  }

  function cancelGesture() {
    gesture = null
    draft.value = null
  }

  function cancelRecording() {
    recording.value = false
    recordedOrder.value = []
  }

  function cancel() {
    cancelGesture()
    cancelRecording()
  }

  watch([scope, tool, pageNumber, disabled], () => {
    cancel()
    selection.value = null
  }, { flush: 'sync' })
  watch(masks, () => {
    cancel()
    if (!selectedRectangle.value) selection.value = null
  }, { flush: 'sync' })

  function resetScope() {
    if (disabled.value || recording.value) return
    commit(emptyPageMask())
    selection.value = null
  }

  function inheritSharedMask() {
    if (disabled.value || recording.value) return
    const next = normalizeOcrMasks(masks.value)
    delete next.pages[pageNumber.value]
    update(next)
    selection.value = null
  }

  function removeSelected() {
    if (disabled.value || recording.value || !selection.value) return
    const mask = normalizeOcrMasks({ default_mask: currentMask.value }).default_mask
    mask[selection.value.kind].splice(selection.value.index, 1)
    commit(mask)
    selection.value = null
  }

  function startRecording() {
    if (disabled.value || currentMask.value.include.length < 2) return
    cancelGesture()
    selection.value = null
    recordedOrder.value = []
    recording.value = true
  }

  function activateRegion(index) {
    if (disabled.value || index < 0 || index >= currentMask.value.include.length) return
    if (recording.value) {
      if (!recordedOrder.value.includes(index)) recordedOrder.value = [...recordedOrder.value, index]
    } else {
      selection.value = { kind: 'include', index }
    }
  }

  function undoRecordedRegion() {
    if (!disabled.value && recording.value) recordedOrder.value = recordedOrder.value.slice(0, -1)
  }

  function finishRecording() {
    if (disabled.value || !canFinishRecording.value) return
    const mask = normalizeOcrMasks({ default_mask: currentMask.value }).default_mask
    mask.include = recordedOrder.value.map(index => mask.include[index])
    cancelRecording()
    commit(mask)
  }

  function regionNumber(index) {
    if (!recording.value) return index + 1
    const position = recordedOrder.value.indexOf(index)
    return position >= 0 ? position + 1 : null
  }

  function pointerDown(event, kind = null, index = null, corner = null) {
    if (disabled.value || event.button !== 0 || !event.isPrimary) return
    const svg = event.currentTarget.ownerSVGElement || event.currentTarget
    if (recording.value) {
      if (kind === 'include') activateRegion(index)
      svg.focus?.({ preventScroll: true })
      event.preventDefault()
      return
    }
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
      if (mask[kind].length >= 200) return
      index = mask[kind].length
      selection.value = { kind, index }
      action = 'draw'
    }
    const original = mask[kind][index]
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
    const next = { include: mask.include.map(r => ({ ...r })), exclude: mask.exclude.map(r => ({ ...r })) }
    next[kind][index] = rect
    draft.value = next
  }

  function pointerUp(event) {
    if (!gesture || gesture.pointerId !== event.pointerId) return
    const point = normalizedPointer(event, gesture.bounds)
    if (!draft.value && point.x === gesture.start.x && point.y === gesture.start.y) {
      cancelGesture()
      return
    }
    pointerMove(event)
    const rect = selectedRectangle.value
    const valid = rect && rect.x1 - rect.x0 > 0.002 && rect.y1 - rect.y0 > 0.002
    if (draft.value && valid) commit(draft.value)
    cancelGesture()
  }

  return { scope, tool, selection, currentMask, selectedRectangle, hasPageOverride,
    recording, recordedOrder, canFinishRecording, startRecording, finishRecording,
    cancelRecording, undoRecordedRegion, activateRegion, regionNumber,
    resetScope, inheritSharedMask, removeSelected, cancel, pointerDown, pointerMove, pointerUp }
}
