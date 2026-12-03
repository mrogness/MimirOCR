<script setup>
/** Roomy, independently scrolling controls beside the PDF canvas. */
defineProps({
  pageNumber: { type: Number, required: true },
  pageInputValue: { type: String, required: true },
  pageCount: { type: Number, required: true },
  canGoBackward: { type: Boolean, required: true },
  canGoForward: { type: Boolean, required: true },
  zoomLevel: { type: Number, required: true },
  maskEditingDisabled: { type: Boolean, required: true },
  maskScope: { type: String, required: true },
  maskTool: { type: String, required: true },
  hasSelection: { type: Boolean, required: true },
  hasPageOverride: { type: Boolean, required: true },
})
const emit = defineEmits([
  'first-page', 'previous-page', 'next-page', 'last-page',
  'update:pageInputValue', 'commit-page', 'zoom-out', 'zoom-in', 'zoom-input', 'fit-height',
  'update:maskScope', 'update:maskTool', 'remove-selected', 'reset-scope', 'inherit-shared',
])
const tools = [
  { value: 'select', label: 'Select / move', description: 'Move a box or resize its corners.' },
  { value: 'include', label: 'Keep area', description: 'Recognize only the text inside.' },
  { value: 'exclude', label: 'Exclude area', description: 'Skip the text inside this box.' },
]
</script>

<template>
  <aside aria-label="Preview controls" class="space-y-5 bg-white p-4 text-sm text-brand-800">
    <section aria-label="Page navigation" class="space-y-3">
      <div class="flex items-center justify-between gap-2">
        <h3 class="font-semibold">Page</h3>
        <label class="flex items-center gap-2">
          <span class="sr-only">Preview page number</span>
          <input :value="pageInputValue" type="text" inputmode="numeric" :disabled="pageCount <= 0"
            class="w-14 rounded-md border border-brand-300 bg-white px-2 py-1.5 text-center"
            @input="emit('update:pageInputValue', $event.target.value)"
            @keydown.enter.prevent="emit('commit-page')" @blur="emit('commit-page')" />
          <span class="text-brand-500">of {{ Math.max(0, pageCount) }}</span>
        </label>
      </div>
      <div class="grid grid-cols-4 gap-2">
        <button type="button" class="preview-control" aria-label="First page" title="First page"
          :disabled="!canGoBackward" @click="emit('first-page')">⏮</button>
        <button type="button" class="preview-control" aria-label="Previous page" title="Previous page"
          :disabled="!canGoBackward" @click="emit('previous-page')">◀</button>
        <button type="button" class="preview-control" aria-label="Next page" title="Next page"
          :disabled="!canGoForward" @click="emit('next-page')">▶</button>
        <button type="button" class="preview-control" aria-label="Last page" title="Last page"
          :disabled="!canGoForward" @click="emit('last-page')">⏭</button>
      </div>
    </section>

    <section aria-label="Preview zoom" class="space-y-3 border-t border-brand-100 pt-4">
      <div class="flex justify-between gap-2">
        <h3 class="font-semibold">Zoom</h3>
        <span class="tabular-nums text-brand-500">{{ Math.round(zoomLevel * 100) }}%</span>
      </div>
      <div class="flex items-center gap-3">
        <button type="button" class="preview-control w-9 shrink-0" aria-label="Zoom out" @click="emit('zoom-out')">−</button>
        <input type="range" min="0.1" max="3" step="0.05" :value="zoomLevel" aria-label="Preview zoom level"
          class="min-w-0 flex-1 accent-brand-700" @input="emit('zoom-input', $event)" />
        <button type="button" class="preview-control w-9 shrink-0" aria-label="Zoom in" @click="emit('zoom-in')">+</button>
      </div>
      <button type="button" class="preview-control w-full" @click="emit('fit-height')">Fit Height</button>
    </section>

    <fieldset :disabled="maskEditingDisabled" class="space-y-3 border-t border-brand-100 pt-4">
      <legend class="float-left mb-3 w-full font-semibold">OCR area</legend>
      <label class="block clear-both">
        <span class="mb-1.5 block text-xs font-medium text-brand-600">Apply edits to</span>
        <select :value="maskScope" aria-label="Mask scope" class="w-full rounded-md border border-brand-300 bg-white px-3 py-2"
          @change="emit('update:maskScope', $event.target.value)">
          <option value="all">All pages</option>
          <option value="page">This page only (page {{ pageNumber }})</option>
        </select>
      </label>
      <div v-if="maskScope === 'all'" class="rounded-md bg-brand-50 p-3 text-xs leading-5 text-brand-600">
        Editing the shared mask. Page overrides stay unchanged.
        <p v-if="hasPageOverride" class="mt-1 font-semibold text-amber-800">
          Page {{ pageNumber }} has an override. Choose “This page only” to inspect it.
        </p>
      </div>
      <p v-else class="text-xs leading-5 text-brand-600">
        {{ hasPageOverride ? 'This page uses its own mask.' : 'This page inherits the shared mask until edited.' }}
      </p>

      <div class="space-y-2">
        <button v-for="tool in tools" :key="tool.value" type="button" :aria-label="tool.label"
          :aria-pressed="maskTool === tool.value" class="w-full rounded-md border px-3 py-2 text-left transition-colors disabled:opacity-50"
          :class="maskTool === tool.value ? 'border-brand-600 bg-brand-50 ring-1 ring-brand-600' : 'border-brand-200 hover:bg-brand-50'"
          @click="emit('update:maskTool', tool.value)">
          <span class="block text-sm font-medium">{{ tool.label }}</span>
          <span class="mt-0.5 block text-xs text-brand-500">{{ tool.description }}</span>
        </button>
      </div>

      <div class="space-y-2 border-t border-brand-100 pt-3">
        <button type="button" class="preview-control w-full" :disabled="!hasSelection" @click="emit('remove-selected')">Delete selected</button>
        <button type="button" class="preview-control w-full" @click="emit('reset-scope')">Clear area</button>
        <button v-if="maskScope === 'page' && hasPageOverride" type="button" class="preview-control w-full"
          @click="emit('inherit-shared')">Use shared mask</button>
      </div>
    </fieldset>
    <p class="border-t border-brand-100 pt-3 text-xs leading-5 text-brand-500">
      Drag on the page to draw. Shaded areas are excluded from OCR.
      Changes apply to the next OCR run.
    </p>
  </aside>
</template>

<style scoped>
.preview-control {
  min-height: 2.25rem;
  border: 1px solid var(--app-brand-300);
  border-radius: 0.375rem;
  padding: 0.375rem 0.5rem;
  font-size: 0.8125rem;
  font-weight: 500;
}
.preview-control:hover:enabled { background: var(--app-brand-50); }
.preview-control:disabled { opacity: 0.45; cursor: not-allowed; }
.preview-control:focus-visible { outline: 2px solid var(--app-brand-500); outline-offset: 2px; }
</style>
