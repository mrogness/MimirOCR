<script setup>
/** @file Zoom controls following page navigation in the top bar. */
defineProps({
  /** Current preview scale relative to its rendered page image. */
  zoomLevel: { type: Number, required: true },
})
const emit = defineEmits([
  /** Decrease the preview scale. */
  'zoom-out',
  /** Increase the preview scale. */
  'zoom-in',
  /** Forward a zoom slider event for validation. */
  'zoom-input',
  /** Fit the displayed page to the available height. */
  'fit-height',
])
</script>

<template>
  <section aria-label="Preview zoom" class="flex min-w-0 items-center gap-2 text-sm text-brand-700">
    <button type="button" class="zoom-button w-9 shrink-0" aria-label="Zoom out" @click="emit('zoom-out')">−</button>
    <input type="range" min="0.1" max="3" step="0.05" :value="zoomLevel" aria-label="Preview zoom level"
      class="w-24 min-w-0 accent-brand-700" @input="emit('zoom-input', $event)" />
    <button type="button" class="zoom-button w-9 shrink-0" aria-label="Zoom in" @click="emit('zoom-in')">+</button>
    <span class="w-11 text-right tabular-nums">{{ Math.round(zoomLevel * 100) }}%</span>
    <button type="button" class="zoom-button px-2" @click="emit('fit-height')">Fit Height</button>
  </section>
</template>

<style scoped>
.zoom-button { min-height: 2.25rem; border: 1px solid var(--app-brand-300); border-radius: 0.375rem; font-size: 0.8125rem; }
.zoom-button:hover { background: var(--app-brand-50); }
.zoom-button:focus-visible { outline: 2px solid var(--app-brand-500); outline-offset: 2px; }
</style>
