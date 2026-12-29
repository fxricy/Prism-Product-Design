<template>
  <label class="switch">
    <input type="checkbox" :checked="modelValue" :disabled="disabled" @change="onChange" />
    <span class="track"></span>
    <span v-if="label" class="sw-label">{{ label }}</span>
  </label>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ modelValue: boolean; disabled?: boolean; label?: string }>(), { disabled: false, label: '' })
const emit = defineEmits<{ (e: 'update:modelValue', value: boolean): void }>()
function onChange(event: Event) {
  emit('update:modelValue', (event.target as HTMLInputElement).checked)
}
</script>
