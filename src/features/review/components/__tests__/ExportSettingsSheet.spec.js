import { mount } from '@vue/test-utils'
import { afterEach, vi } from 'vitest'
import ExportSettingsSheet from '../ExportSettingsSheet.vue'
import { ref } from 'vue'
import { useExportPdf } from '../../composables/useExportPdf'
import { getProjectSettings } from '../../../../shared/services/appSettings'

function mountSheet(overrides = {}) {
  return mount(ExportSettingsSheet, { attachTo: document.body, props: {
    show: true, isExporting: false,
    settings: { layout_mode: 'source-lines', fit_text_to_page: true, font_family: 'Times-Roman', font_size: 12 },
    ...overrides,
  } })
}

afterEach(() => { document.body.innerHTML = '' })

describe('export settings dialog', () => {
  it('offers the shared one-page or spread choice and persists edits', async () => {
    const api = useExportPdf({ projectId: ref(7), backendFetch: vi.fn() })
    const wrapper = mountSheet({ settings: api.exportSettings.value })
    const select = document.querySelector('[role="dialog"] select')
    expect(select.value).toBe('split-spread')
    select.value = 'single'
    select.dispatchEvent(new Event('change', { bubbles: true }))
    await wrapper.vm.$nextTick()
    expect(getProjectSettings(7).spreadMode).toBe('single')
    expect(api.exportSettings.value.spread_mode).toBe('single')
  })

  it('updates layout settings and shows the applicable options', async () => {
    const wrapper = mountSheet()
    const dialog = document.querySelector('[role="dialog"]')
    expect(dialog.textContent).toContain('Preferred text size')
    const fit = [...dialog.querySelectorAll('input[type="checkbox"]')][0]
    fit.click()
    await wrapper.vm.$nextTick()
    expect(dialog.textContent).toContain('may not appear in the exported')
    dialog.querySelector('input[value="reading"]').click()
    await wrapper.vm.$nextTick()
    expect(wrapper.props('settings').layout_mode).toBe('reading')
    expect(dialog.textContent).toContain('Join words split across lines')
    expect(dialog.textContent).not.toContain('Automatically fit text')
  })

  it('emits export requests from the visible dialog buttons', () => {
    const wrapper = mountSheet()
    const buttons = [...document.querySelectorAll('[role="dialog"] button')]
    buttons.find(b => b.textContent.trim() === 'Export PDF').click()
    buttons.find(b => b.textContent.includes('Training Data')).click()
    expect(wrapper.emitted('export-pdf')).toHaveLength(1)
    expect(wrapper.emitted('export-training-data')).toHaveLength(1)
  })

  it('offers original-page transcription and hides settings that cannot change source geometry', async () => {
    const wrapper = mountSheet()
    const dialog = document.querySelector('[role="dialog"]')
    dialog.querySelector('input[value="original-overlay"]').click()
    await wrapper.vm.$nextTick()
    expect(wrapper.props('settings').layout_mode).toBe('original-overlay')
    expect(dialog.textContent).toContain('Maximum text size')
    expect(dialog.textContent).toContain('Source page layout')
    expect(dialog.textContent).toContain('Text Modernization')
    for (const unused of ['Paper size', 'Margins (inches)', 'Line spacing', 'Automatically fit text', 'Join words split']) {
      expect(dialog.textContent).not.toContain(unused)
    }
    dialog.querySelector('input[value="reading"]').click()
    await wrapper.vm.$nextTick()
    expect(dialog.textContent).toContain('Paper size')
  })

  it('supports Escape and removes its listener after unmount', () => {
    const removeListener = vi.spyOn(window, 'removeEventListener')
    const wrapper = mountSheet()
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
    expect(removeListener).toHaveBeenCalledWith('keydown', expect.any(Function))
  })

  it('blocks close and duplicate actions while exporting', () => {
    const wrapper = mountSheet({ isExporting: true })
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    for (const button of document.querySelectorAll('[role="dialog"] button')) {
      expect(button.disabled).toBe(true)
      button.click()
    }
    expect(wrapper.emitted('close')).toBeUndefined()
    expect(wrapper.emitted('export-pdf')).toBeUndefined()
  })

  it('shows the constructed-page count and finalization status on the PDF action', () => {
    const wrapper = mountSheet({ isExporting: true, exportButtonLabel: 'Exporting 3/3', exportStatusMessage: 'Finishing PDF…' })
    const dialog = document.querySelector('[role="dialog"]')
    expect([...dialog.querySelectorAll('button')].find(button => button.textContent.trim() === 'Exporting 3/3').disabled).toBe(true)
    expect(dialog.querySelector('[role="status"]').textContent).toBe('Finishing PDF…')
    wrapper.unmount()
  })
})
