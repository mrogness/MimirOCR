<script setup>
/** The same source-page interpretation is editable during setup and export. */
import { useId } from 'vue'

defineProps({
  modelValue: { type: String, default: 'split-spread' },
  disabled: { type: Boolean, default: false },
})
const emit = defineEmits(['update:modelValue'])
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
