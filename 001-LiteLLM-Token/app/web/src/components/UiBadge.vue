<template>
  <span class="badge" :class="[tone]"><i v-if="dot" class="dot"></i>{{ text }}</span>
</template>

<script setup lang="ts">
withDefaults(defineProps<{ text: string; tone?: string; dot?: boolean }>(), { tone: 'plain', dot: false })
</script>
