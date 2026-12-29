<template>
  <div class="toast-host">
    <div v-for="item in toastState.items" :key="item.id" class="toast" :class="item.tone === 'ok' ? 'ok' : item.tone === 'bad' ? 'bad' : ''">
      {{ item.text }}
    </div>
  </div>
</template>

<script setup lang="ts">
import { toastState } from '../composables/toast'
</script>
