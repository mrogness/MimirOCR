import { applyBrandTheme, getProjectSettings, getSavedBrandTheme, saveBrandTheme, saveProjectSettings } from '../appSettings'
import { ref } from 'vue'
import { useProjectSpreadMode } from '../appSettings'

describe('persisted application settings', () => {
  it('refreshes layout readers when another app window changes the project setting', () => {
    const mode = useProjectSpreadMode(ref(7))
    expect(mode.value).toBe('split-spread')
    localStorage.setItem('mimir.projectSettings.7', JSON.stringify({ spreadMode: 'single' }))
    window.dispatchEvent(new StorageEvent('storage', { key: 'mimir.projectSettings.7' }))
    expect(mode.value).toBe('single')
  })
  it('normalizes and applies a theme', () => {
    expect(saveBrandTheme(' TEAL ')).toBe('teal')
    expect(getSavedBrandTheme()).toBe('teal')
    expect(document.documentElement.getAttribute('data-brand-theme')).toBe('teal')
    expect(applyBrandTheme('invalid')).toBe('slate')
  })

  it.each(['{broken', 'null', '42', '"text"'])('recovers from invalid stored JSON: %s', raw => {
    localStorage.setItem('mimir.projectSettings.1', raw)
    expect(getProjectSettings(1)).toEqual({
      dpi: 300, binarizationThreshold: 170, spreadMode: 'split-spread',
      strictTopToBottom: false, ijDisambiguation: true,
      pageMasks: { default_mask: { include: null, exclude: [] }, pages: {} }, maskSource: '',
    })
  })

  it('merges partial updates and isolates projects', () => {
    saveProjectSettings(1, { dpi: 600, spreadMode: 'single' })
    saveProjectSettings(1, { ijDisambiguation: false })
    expect(getProjectSettings(1)).toMatchObject({ dpi: 600, spreadMode: 'single', ijDisambiguation: false })
    expect(getProjectSettings(2)).toMatchObject({ dpi: 300, ijDisambiguation: true })
  })

  it('normalizes invalid values without writing invalid project identifiers', () => {
    expect(saveProjectSettings(1, { dpi: -1, binarizationThreshold: 'bad', spreadMode: 'bad' }))
      .toMatchObject({ dpi: 300, binarizationThreshold: 170, spreadMode: 'split-spread' })
    const count = localStorage.length
    saveProjectSettings(null, { dpi: 600 })
    saveProjectSettings(-1, { dpi: 600 })
    expect(localStorage.length).toBe(count)
  })

  it('persists independent masks by project and rejects corrupt saved geometry', () => {
    const masks = { default_mask: { include: null, exclude: [{ x0: 0, y0: 0, x1: 1, y1: .1 }] },
      pages: { 2: { include: null, exclude: [] } } }
    saveProjectSettings(1, { pageMasks: masks, maskSource: 'book.pdf' })
    expect(getProjectSettings(1).pageMasks).toEqual(masks)
    expect(getProjectSettings(1).maskSource).toBe('book.pdf')
    expect(getProjectSettings(2).pageMasks.default_mask.exclude).toEqual([])
    const loaded = getProjectSettings(1)
    loaded.pageMasks.default_mask.exclude[0].y1 = .5
    expect(getProjectSettings(1).pageMasks.default_mask.exclude[0].y1).toBe(.1)
    saveProjectSettings(1, { pageMasks: { default_mask: { include: { x0: 1, x1: 0 }, exclude: [null] }, pages: { '-1': {} } } })
    expect(getProjectSettings(1).pageMasks).toEqual({ default_mask: { include: null, exclude: [] }, pages: {} })
  })
})
