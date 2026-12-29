<template>
  <div class="table-foot">
    <span>共 {{ total }} 条 · 每页 {{ pageSize }} 条</span>
    <div class="pager">
      <button type="button" :disabled="page <= 1" @click="go(page - 1)">‹</button>
      <button v-for="item in pages" :key="item" type="button" :class="{ on: item === page }" @click="go(item)">{{ item }}</button>
      <button type="button" :disabled="page >= maxPage" @click="go(page + 1)">›</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{ page: number; pageSize: number; total: number }>(), {})
const emit = defineEmits<{ (e: 'change', page: number): void }>()

const maxPage = computed(() => Math.max(1, Math.ceil(props.total / props.pageSize)))
const pages = computed(() => {
  const list: number[] = []
  const start = Math.max(1, Math.min(props.page - 2, maxPage.value - 4))
  for (let index = start; index < start + 5 && index <= maxPage.value; index += 1) list.push(index)
  return list
})

function go(page: number) {
  if (page < 1 || page > maxPage.value || page === props.page) return
  emit('change', page)
}
</script>
