<template>
  <div class="kpi" :class="tone">
    <div class="k-label">{{ label }}<span v-if="hint" class="dim">· {{ hint }}</span></div>
    <div class="k-value">{{ value }}</div>
    <div class="k-foot"><slot /></div>
  </div>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ label: string; value: string | number; hint?: string; tone?: string }>(), { tone: '', hint: '' })
</script>
