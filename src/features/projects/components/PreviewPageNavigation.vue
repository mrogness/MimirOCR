<script setup>
/** @file Page selection in the preview's top bar, separate from editing tools. */
defineProps({
  /** Uncommitted page-number input shown to the user. */
  pageInputValue: { type: String, required: true },
  /** Number of source pages available for preview. */
  pageCount: { type: Number, required: true },
  /** Enable navigation to an earlier page. */
  canGoBackward: { type: Boolean, required: true },
  /** Enable navigation to a later page. */
  canGoForward: { type: Boolean, required: true },
})
const emit = defineEmits([
  /** Navigate to the first source page. */
  'first-page',
  /** Navigate to the preceding source page. */
  'previous-page',
  /** Navigate to the following source page. */
  'next-page',
  /** Navigate to the last source page. */
  'last-page',
  /** Publish the uncommitted page-number input. */
  'update:pageInputValue',
  /** Validate and navigate to the entered page. */
  'commit-page',
])
</script>

<template>
  <nav aria-label="Page navigation" class="ml-auto flex shrink-0 items-center gap-2">
    <button type="button" class="page-button" aria-label="First page" title="First page"
      :disabled="!canGoBackward" @click="emit('first-page')">⏮</button>
    <button type="button" class="page-button" aria-label="Previous page" title="Previous page"
      :disabled="!canGoBackward" @click="emit('previous-page')">◀</button>
    <label class="flex items-center gap-2 text-sm text-brand-600">
      <span class="sr-only">Preview page number</span>
      <input :value="pageInputValue" type="text" inputmode="numeric" :disabled="pageCount <= 0"
        class="w-14 rounded-md border border-brand-300 bg-white px-2 py-1.5 text-center text-brand-900"
        @input="emit('update:pageInputValue', $event.target.value)"
        @keydown.enter.prevent="emit('commit-page')" @blur="emit('commit-page')" />
      <span>/ {{ Math.max(0, pageCount) }}</span>
    </label>
    <button type="button" class="page-button" aria-label="Next page" title="Next page"
      :disabled="!canGoForward" @click="emit('next-page')">▶</button>
    <button type="button" class="page-button" aria-label="Last page" title="Last page"
      :disabled="!canGoForward" @click="emit('last-page')">⏭</button>
  </nav>
</template>

<style scoped>
.page-button {
  width: 2.25rem;
  min-height: 2.25rem;
  border: 1px solid var(--app-brand-300);
  border-radius: 0.375rem;
  font-size: 0.8125rem;
  color: var(--app-brand-800);
}
.page-button:hover:enabled { background: var(--app-brand-50); }
.page-button:disabled { opacity: 0.45; cursor: not-allowed; }
.page-button:focus-visible { outline: 2px solid var(--app-brand-500); outline-offset: 2px; }
</style>
