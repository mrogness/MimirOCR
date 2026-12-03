import { nextTick, ref } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import { useOcrMaskEditor } from '../useOcrMaskEditor'
import { emptyOcrMasks, normalizedPointer } from '../../ocrMasks'

function harness(initial = emptyOcrMasks()) {
  const masks = ref(initial)
  const pageNumber = ref(1)
  const disabled = ref(false)
  const update = vi.fn(value => { masks.value = value })
  const editor = useOcrMaskEditor({ masks, pageNumber, disabled, update })
  const svg = { getBoundingClientRect: () => ({ left: 50, top: 100, width: 500, height: 1000 }),
    setPointerCapture: vi.fn() }
  const event = (x, y) => ({ clientX: 50 + x * 500, clientY: 100 + y * 1000,
    currentTarget: svg, button: 0, isPrimary: true, pointerId: 1, preventDefault: vi.fn() })
  const drag = (from, to, kind, index, corner) => {
    editor.pointerDown(event(...from), kind, index, corner)
    editor.pointerMove(event(...to))
    editor.pointerUp(event(...to))
  }
  return { editor, masks, pageNumber, disabled, update, event, drag }
}

describe('OCR mask editing', () => {
  it('defaults to all pages and normalizes reversed drawing gestures', async () => {
    const h = harness()
    expect(h.editor.scope.value).toBe('all')
    h.editor.tool.value = 'exclude'
    await nextTick()
    h.drag([.8, .3], [.2, .1])
    expect(h.masks.value.default_mask.exclude).toEqual([{ x0: .2, y0: .1, x1: .8, y1: .3 }])
    expect(h.masks.value.pages).toEqual({})
  })

  it('snapshots shared rectangles on a page edit and restores inheritance explicitly', async () => {
    const h = harness({ default_mask: { include: null, exclude: [{ x0: 0, y0: 0, x1: 1, y1: .1 }] }, pages: {} })
    h.editor.scope.value = 'page'
    h.editor.tool.value = 'include'
    await nextTick()
    h.drag([.1, .2], [.9, .8])
    expect(h.masks.value.pages[1].exclude).toHaveLength(1)
    expect(h.masks.value.default_mask.include).toBeNull()
    await nextTick()
    h.editor.resetScope()
    expect(h.masks.value.pages[1]).toEqual({ include: null, exclude: [] })
    expect(h.masks.value.default_mask.exclude).toHaveLength(1)
    h.editor.inheritSharedMask()
    expect(h.masks.value.pages).toEqual({})
  })

  it('keeps existing page overrides when editing the shared mask', async () => {
    const h = harness({ default_mask: { include: null, exclude: [] }, pages: { 2: { include: null, exclude: [] } } })
    h.editor.tool.value = 'exclude'
    await nextTick()
    h.drag([0, 0], [1, .1])
    expect(h.masks.value.pages[2].exclude).toEqual([])
  })

  it('moves within page bounds, resizes corners, and removes selected rectangles', async () => {
    const h = harness({ default_mask: { include: { x0: .2, y0: .2, x1: .8, y1: .8 }, exclude: [] }, pages: {} })
    h.drag([.5, .5], [1, 1], 'include')
    expect(h.masks.value.default_mask.include.x1).toBe(1)
    expect(h.masks.value.default_mask.include.x0).toBeCloseTo(.4)
    await nextTick()
    h.drag([1, 1], [.8, .9], 'include', null, 'se')
    expect(h.masks.value.default_mask.include.x1).toBe(.8)
    expect(h.masks.value.default_mask.include.y1).toBe(.9)
    await nextTick()
    h.editor.pointerDown(h.event(.6, .6), 'include')
    h.editor.pointerUp(h.event(.6, .6))
    h.editor.removeSelected()
    expect(h.masks.value.default_mask.include).toBeNull()
  })

  it('cancels unfinished gestures on navigation and blocks edits while disabled', async () => {
    const h = harness()
    h.editor.tool.value = 'exclude'
    await nextTick()
    h.editor.pointerDown(h.event(.1, .1))
    h.editor.pointerMove(h.event(.5, .5))
    h.pageNumber.value = 2
    await nextTick()
    h.editor.pointerUp(h.event(.5, .5))
    expect(h.update).not.toHaveBeenCalled()
    h.disabled.value = true
    await nextTick()
    h.drag([.1, .1], [.5, .5])
    h.editor.resetScope()
    expect(h.update).not.toHaveBeenCalled()
  })

  it('ignores a click without creating an override and rejects tiny rectangles', async () => {
    const h = harness({ default_mask: { include: { x0: .1, y0: .1, x1: .9, y1: .9 }, exclude: [] }, pages: {} })
    h.editor.scope.value = 'page'
    await nextTick()
    h.editor.pointerDown(h.event(.5, .5), 'include')
    h.editor.pointerUp(h.event(.5, .5))
    expect(h.update).not.toHaveBeenCalled()
    h.editor.tool.value = 'exclude'
    await nextTick()
    h.drag([.1, .1], [.1001, .1001])
    expect(h.update).not.toHaveBeenCalled()
  })

  it('uses image bounds at any zoom and clamps out-of-page pointer positions', () => {
    for (const scale of [.5, 1, 3]) {
      expect(normalizedPointer({ clientX: 20 + 100 * scale, clientY: 30 + 200 * scale },
        { left: 20, top: 30, width: 200 * scale, height: 400 * scale })).toEqual({ x: .5, y: .5 })
    }
    expect(normalizedPointer({ clientX: -100, clientY: 1000 },
      { left: 0, top: 0, width: 100, height: 100 })).toEqual({ x: 0, y: 1 })
  })
})
