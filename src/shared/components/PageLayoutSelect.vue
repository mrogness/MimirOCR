<script setup>
/** @file Shared source-page interpretation for setup and export. */
import { useId } from 'vue'

defineProps({
  /** Source scan interpretation: single page or two-page spread. */
  modelValue: { type: String, default: 'split-spread' },
  /** Disable layout changes while controls are locked. */
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits([
  /** Publish the selected source-page interpretation. */
  'update:modelValue',
])
const inputId = useId()
</script>

<template>
  <div>
    <label :for="inputId" class="block text-sm font-medium text-brand-800">Source page layout</label>
    <select :id="inputId" :value="modelValue" :disabled="disabled" :aria-describedby="`${inputId}-help`"
      class="mt-1.5 w-full rounded-md border border-brand-300 bg-white px-3 py-2 text-sm text-brand-900 disabled:opacity-60"
      @change="emit('update:modelValue', $event.target.value)">
      <option value="single">One page per scan</option>
      <option value="split-spread">Two-page spread per scan</option>
    </select>
    <p :id="`${inputId}-help`" class="mt-2 text-xs leading-5 text-brand-600">
      Two-page spreads are split into left and right pages for export.
      This choice is shared between project settings and export.
    </p>
  </div>
</template>
