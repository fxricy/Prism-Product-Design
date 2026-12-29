<template>
  <div class="table-wrap">
    <table class="tbl">
      <thead>
        <tr>
          <th v-if="selectable" class="check">
            <input type="checkbox" :checked="allSelected" @change="toggleAll" />
          </th>
          <th v-for="col in columns" :key="col.key" :class="{ 'cell-num': col.align === 'right', 'cell-act': col.align === 'action' }" :style="{ width: col.width }">
            {{ col.label }}
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="loading">
          <td :colspan="columns.length + (selectable ? 1 : 0)"><div class="loading">加载中…</div></td>
        </tr>
        <tr v-else-if="!rows.length">
          <td :colspan="columns.length + (selectable ? 1 : 0)"><div class="tbl-empty">{{ empty }}</div></td>
        </tr>
        <template v-else>
          <tr v-for="row in rows" :key="keyOf(row)" :class="{ sel: isSelected(row) }">
            <td v-if="selectable" class="check">
              <input type="checkbox" :checked="isSelected(row)" @change="toggleRow(row)" />
            </td>
            <td v-for="col in columns" :key="col.key" :class="{ 'cell-num': col.align === 'right', 'cell-act': col.align === 'action' }">
              <slot :name="`cell-${col.key}`" :row="row" :value="row[col.key]">{{ display(row[col.key]) }}</slot>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'

export interface Column {
  key: string
  label: string
  width?: string
  align?: 'left' | 'right' | 'action'
}

const props = withDefaults(
  defineProps<{
    columns: Column[]
    rows: any[]
    rowKey?: (row: any) => string
    selectable?: boolean
    loading?: boolean
    empty?: string
    selected?: string[]
  }>(),
  { selectable: false, loading: false, empty: '暂无数据', selected: () => [], rowKey: undefined as any }
)
const emit = defineEmits<{ (e: 'update:selected', value: string[]): void }>()

const keyOf = (row: any) => (props.rowKey ? props.rowKey(row) : row.id ?? row.request_id ?? row.event_no)

const allSelected = computed(() => props.rows.length > 0 && props.rows.every((row) => props.selected.includes(keyOf(row))))

function isSelected(row: any) {
  return props.selected.includes(keyOf(row))
}

function toggleRow(row: any) {
  const key = keyOf(row)
  const next = props.selected.includes(key) ? props.selected.filter((item) => item !== key) : [...props.selected, key]
  emit('update:selected', next)
}

function toggleAll() {
  emit('update:selected', allSelected.value ? [] : props.rows.map((row) => keyOf(row)))
}

function display(value: any) {
  if (value === null || value === undefined || value === '') return '—'
  return String(value)
}
</script>
