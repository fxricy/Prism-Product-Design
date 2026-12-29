<template>
  <div class="notice" :class="tone">
    <div class="n-body">
      <div v-if="title" class="n-title">{{ title }}</div>
      <div><slot /></div>
    </div>
    <div v-if="$slots.actions" class="n-actions"><slot name="actions" /></div>
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ title?: string; tone?: string }>(), { title: '', tone: '' })
</script>
