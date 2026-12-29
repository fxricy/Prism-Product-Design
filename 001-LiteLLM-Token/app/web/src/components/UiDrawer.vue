<template>
  <div v-if="modelValue" class="drawer-overlay" @click.self="close">
    <div class="drawer" :class="{ wide }">
      <div class="drawer-head">
        <div class="grow">
          <h2>{{ title }}</h2>
          <p v-if="sub" class="d-sub">{{ sub }}</p>
        </div>
        <button class="btn text muted sm" type="button" @click="close">关闭</button>
      </div>
      <div class="drawer-body"><slot /></div>
      <div v-if="$slots.footer" class="drawer-foot"><slot name="footer" /></div>
    </div>
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ modelValue: boolean; title: string; sub?: string; wide?: boolean }>(), { sub: '', wide: false })
const emit = defineEmits<{ (e: 'update:modelValue', value: boolean): void }>()
function close() {
  emit('update:modelValue', false)
}
</script>
