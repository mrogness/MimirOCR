import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'
import { describe, expect, it, vi } from 'vitest'
import BinarizedPdfPreview from '../BinarizedPdfPreview.vue'
import { emptyOcrMasks } from '../../ocrMasks'

vi.mock('../../composables/usePdfBinarizationPreview', async () => {
  const { ref } = await import('vue')
  return { usePdfBinarizationPreview: () => ({
    pageCount: ref(3), previewImageUrl: ref('data:image/png;base64,preview'),
    previewAspectRatio: ref(.5), isLoadingDocument: ref(false),
    isRenderingPage: ref(false), isApplyingThreshold: ref(false), errorMessage: ref(''),
  }) }
})

async function mountEditor(props = {}) {
  const wrapper = mount(BinarizedPdfPreview, { props: { pdfUrl: 'blob:test', pageMasks: emptyOcrMasks(), ...props } })
  await nextTick()
  const svg = wrapper.get('svg')
  svg.element.getBoundingClientRect = () => ({ left: 20, top: 30, width: 500, height: 1000 })
  svg.element.setPointerCapture = vi.fn()
  return { wrapper, svg }
}

async function draw(svg) {
  const pointer = { button: 0, isPrimary: true, pointerId: 1 }
  await svg.trigger('pointerdown', { ...pointer, clientX: 70, clientY: 130 })
  await svg.trigger('pointermove', { ...pointer, clientX: 470, clientY: 230 })
  await svg.trigger('pointerup', { ...pointer, clientX: 470, clientY: 230 })
}

describe('PDF preview mask integration', () => {
  it('emits a shared rectangle, then an independent override on the next page', async () => {
    const { wrapper, svg } = await mountEditor()
    expect(wrapper.get('[aria-label="Mask scope"]').element.value).toBe('all')
    await wrapper.findAll('button').find(b => b.text() === 'Exclude area').trigger('click')
    await draw(svg)
    const shared = wrapper.emitted('update:pageMasks')[0][0]
    expect(shared.default_mask.exclude).toEqual([{ x0: .1, y0: .1, x1: .9, y1: .2 }])
    await wrapper.setProps({ pageMasks: shared })
    await wrapper.findAll('button').find(b => b.text() === '▶').trigger('click')
    await wrapper.get('[aria-label="Mask scope"]').setValue('page')
    await draw(svg)
    const overridden = wrapper.emitted('update:pageMasks').at(-1)[0]
    expect(overridden.default_mask).toEqual(shared.default_mask)
    expect(overridden.pages[2].exclude).toHaveLength(2)
    expect(overridden.pages[1]).toBeUndefined()
  })

  it('blocks SVG editing as well as controls during OCR', async () => {
    const { wrapper, svg } = await mountEditor({ masksDisabled: true })
    expect(wrapper.get('fieldset').element.disabled).toBe(true)
    await draw(svg)
    expect(wrapper.emitted('update:pageMasks')).toBeUndefined()
  })
})
