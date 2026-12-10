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

async function draw(svg, from = [70, 130], to = [470, 230]) {
  const pointer = { button: 0, isPrimary: true, pointerId: 1 }
  await svg.trigger('pointerdown', { ...pointer, clientX: from[0], clientY: from[1] })
  await svg.trigger('pointermove', { ...pointer, clientX: to[0], clientY: to[1] })
  await svg.trigger('pointerup', { ...pointer, clientX: to[0], clientY: to[1] })
}

describe('PDF preview mask integration', () => {
  it('keeps page navigation in the header and omits DPI and spread badges', async () => {
    const { wrapper } = await mountEditor()
    expect(wrapper.get('header [aria-label="Page navigation"]').exists()).toBe(true)
    expect(wrapper.get('[aria-label="Preview controls"]').find('[aria-label="Page navigation"]').exists()).toBe(false)
    expect(wrapper.get('header').text()).not.toMatch(/DPI|spread/i)
    const zoom = wrapper.get('header [aria-label="Preview zoom"]')
    expect(wrapper.get('[aria-label="Page navigation"]').element.compareDocumentPosition(zoom.element)
      & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(wrapper.get('[aria-label="Preview controls"]').find('[aria-label="Preview zoom"]').exists()).toBe(false)
    await wrapper.get('[aria-label="Preview zoom level"]').setValue('1.5')
    expect(zoom.text()).toContain('150%')
    await wrapper.get('[aria-label="Next page"]').trigger('click')
    expect(wrapper.get('[aria-label="Page navigation"] input').element.value).toBe('2')
  })

  it('shows click numbers only on recorded regions and commits their order', async () => {
    const { wrapper, svg } = await mountEditor()
    await wrapper.get('[aria-label="Add text region"]').trigger('click')
    await draw(svg, [70, 130], [220, 800])
    await wrapper.setProps({ pageMasks: wrapper.emitted('update:pageMasks').at(-1)[0] })
    await draw(svg, [320, 130], [470, 800])
    await wrapper.setProps({ pageMasks: wrapper.emitted('update:pageMasks').at(-1)[0] })
    expect(wrapper.findAll('svg text').map(node => node.text())).toEqual(['1', '2'])
    expect(wrapper.find('ol[aria-label="Text regions"]').exists()).toBe(false)
    expect(wrapper.findAll('button').some(button => /^Region \d+$/.test(button.text()))).toBe(false)
    await wrapper.findAll('button').find(b => b.text() === 'Record reading order').trigger('click')
    expect(wrapper.findAll('svg text')).toHaveLength(0)
    const click = { button: 0, isPrimary: true, pointerId: 1 }
    await wrapper.get('[data-text-region="1"]').trigger('pointerdown', click)
    expect(wrapper.findAll('svg text').map(node => node.text())).toEqual(['1'])
    expect(wrapper.findAll('button').find(b => b.text() === 'Finish reading order').element.disabled).toBe(true)
    await wrapper.get('[data-text-region="0"]').trigger('pointerdown', click)
    expect(wrapper.findAll('svg text').map(node => node.text())).toEqual(['2', '1'])
    await wrapper.findAll('button').find(b => b.text() === 'Finish reading order').trigger('click')
    const saved = wrapper.emitted('update:pageMasks').at(-1)[0]
    expect(saved.default_mask.include.map(r => r.x0)).toEqual([.6, .1])
  })

  it('edits the same threshold through the preview number and slider controls', async () => {
    const { wrapper } = await mountEditor({ threshold: 170 })
    const number = wrapper.get('[aria-label="Binarization settings"] input[type="number"]')
    const slider = wrapper.get('[aria-label="Binarization threshold slider"]')
    await number.setValue('205')
    expect(wrapper.emitted('update:threshold').at(-1)).toEqual([205])
    await wrapper.setProps({ threshold: 205 })
    expect(slider.element.value).toBe('205')
    await slider.setValue('195')
    expect(wrapper.emitted('update:threshold').at(-1)).toEqual([195])
    await wrapper.setProps({ threshold: 195 })
    expect(number.element.value).toBe('195')
    await number.setValue('999')
    expect(wrapper.emitted('update:threshold').at(-1)).toEqual([256])
  })

  it('emits a shared rectangle, then an independent override on the next page', async () => {
    const { wrapper, svg } = await mountEditor()
    expect(wrapper.get('[aria-label="Mask scope"]').element.value).toBe('all')
    await wrapper.get('[aria-label="Exclude area"]').trigger('click')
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
    expect(wrapper.get('[aria-label="OCR area controls"]').element.disabled).toBe(true)
    expect(wrapper.get('[aria-label="Binarization settings"]').element.disabled).toBe(true)
    await wrapper.get('[aria-label="Binarization threshold slider"]').setValue('210')
    expect(wrapper.emitted('update:threshold')).toBeUndefined()
    await draw(svg)
    expect(wrapper.emitted('update:pageMasks')).toBeUndefined()
  })
})
