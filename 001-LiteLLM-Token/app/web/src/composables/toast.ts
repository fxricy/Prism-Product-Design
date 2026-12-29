import { reactive } from 'vue'

export type ToastTone = 'ok' | 'bad' | 'info'

export const toastState = reactive<{ items: { id: number; text: string; tone: ToastTone }[] }>({ items: [] })

let seq = 0

function push(text: string, tone: ToastTone = 'info', ttl = 3200) {
  const id = ++seq
  toastState.items.push({ id, text, tone })
  window.setTimeout(() => {
    const index = toastState.items.findIndex((item) => item.id === id)
    if (index >= 0) toastState.items.splice(index, 1)
  }, ttl)
}

export const toast = {
  ok: (text: string) => push(text, 'ok'),
  bad: (text: string) => push(text, 'bad', 4200),
  info: (text: string) => push(text, 'info')
}

export function errorText(error: unknown): string {
  if (error instanceof Error) return error.message
  return String(error)
}
