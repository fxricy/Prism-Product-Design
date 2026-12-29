<template>
  <div v-if="modelValue" class="overlay" @click.self="close">
    <div class="modal" :class="size">
      <div class="modal-head">
        <div class="grow">
          <h2>{{ title }}</h2>
          <p v-if="sub" class="m-sub">{{ sub }}</p>
        </div>
        <button class="btn text muted sm" type="button" @click="close">关闭</button>
      </div>
      <div class="modal-body"><slot /></div>
      <div v-if="$slots.footer" class="modal-foot"><slot name="footer" /></div>
    </div>
  </div>
</template>

<script setup lang="ts">
const props = withDefaults(defineProps<{ modelValue: boolean; title: string; sub?: string; size?: string }>(), { size: '', sub: '' })
const emit = defineEmits<{ (e: 'update:modelValue', value: boolean): void }>()
function close() {
  emit('update:modelValue', false)
}
void props
</script>
