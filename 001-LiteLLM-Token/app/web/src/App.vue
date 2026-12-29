<template>
  <router-view v-if="isLogin" />
  <div v-else class="app">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark">T</div>
        <div class="brand-txt">
          <div class="brand-name">Token 治理</div>
          <div class="brand-sub">001-LiteLLM-Token</div>
        </div>
      </div>
      <div class="side-tag"><i class="dot"></i><span>{{ session.envLabel === 'prod' ? '生产环境' : '内部验证环境' }}</span></div>
      <nav class="nav">
        <div v-for="group in navGroups" :key="group.label" class="nav-group">
          <div class="nav-label">{{ group.label }}</div>
          <router-link v-for="item in group.items" :key="item.path" :to="item.path" class="nav-item" :class="{ active: isActive(item.path) }">
            <span class="t">{{ item.title }}</span>
            <span v-if="item.path === '/events' && pendingCount > 0" class="nav-badge">{{ pendingCount }}</span>
          </router-link>
        </div>
      </nav>
      <div class="side-foot">
        <div>v0.1.0 · 数据面 :4000</div>
        <div>治理前置 · 自托管</div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <div class="crumb">
          <span>控制台</span>
          <span class="sep">/</span>
          <b>{{ currentTitle }}</b>
        </div>
        <div class="spacer"></div>
        <div class="notify">
          <button class="notify-btn" type="button" title="站内通知" @click="toggleNotify">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round">
              <path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
              <path d="M13.7 21a2 2 0 0 1-3.4 0" />
            </svg>
            <span v-if="unread > 0" class="notify-badge">{{ unread > 99 ? '99+' : unread }}</span>
          </button>
          <div v-if="notifyOpen" class="notify-panel">
            <div class="notify-head">
              <b>站内通知</b>
              <button v-if="unread > 0" class="link" type="button" @click="markAllRead">全部已读</button>
            </div>
            <div v-if="!notifications.length" class="notify-empty">暂无通知</div>
            <button
              v-for="item in notifications"
              :key="item.id"
              class="notify-item"
              :class="{ on: !item.read_at }"
              type="button"
              @click="openNotify(item)"
            >
              <span class="t ell">{{ item.title }}</span>
              <span class="s ell">{{ item.body || '—' }}</span>
              <span class="d">{{ formatDateTime(item.created_at) }}</span>
            </button>
            <div class="notify-foot"><router-link class="link" to="/events">进入告警中心 →</router-link></div>
          </div>
        </div>
        <span class="env-pill" :class="{ prod: session.envLabel === 'prod' }">{{ session.envLabel }}</span>
        <div class="who">
          <span class="avatar">{{ (session.username || 'A').slice(0, 1).toUpperCase() }}</span>
          <span>{{ session.username }}</span>
        </div>
        <button class="btn text muted sm" type="button" @click="showPassword = true">修改密码</button>
        <button class="btn text muted sm" type="button" @click="onLogout">退出</button>
      </header>

      <div class="page-host">
        <router-view :key="route.path" />
      </div>

      <footer class="footer">
        <span>001-LiteLLM-Token · 内部验证版本</span>
        <span>不采集提示词原文，仅保留命中片段与指纹</span>
        <div class="right"><span>时区 Asia/Shanghai</span></div>
      </footer>
    </div>

    <UiModal v-model="showPassword" title="修改管理员密码" sub="至少 12 位，包含大小写字母、数字、符号中的三类">
      <div class="stack" style="gap: 16px">
        <div class="field">
          <label>原密码 <span class="req">*</span></label>
          <input v-model="pwd.old" class="input" type="password" autocomplete="current-password" />
        </div>
        <div class="field">
          <label>新密码 <span class="req">*</span></label>
          <input v-model="pwd.next" class="input" type="password" autocomplete="new-password" />
        </div>
        <div class="field">
          <label>确认新密码 <span class="req">*</span></label>
          <input v-model="pwd.confirm" class="input" type="password" autocomplete="new-password" />
        </div>
      </div>
      <template #footer>
        <span class="left">修改后需重新登录</span>
        <button class="btn" type="button" @click="showPassword = false">取消</button>
        <button class="btn primary" type="button" :disabled="saving" @click="changePassword">保存</button>
      </template>
    </UiModal>
    <UiToasts />
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import UiModal from './components/UiModal.vue'
import UiToasts from './components/UiToasts.vue'
import { api } from './api/client'
import { formatDateTime } from './api/format'
import { session, logout } from './composables/session'
import { errorText, toast } from './composables/toast'

const route = useRoute()
const router = useRouter()
const pendingCount = ref(0)
const showPassword = ref(false)
const saving = ref(false)
const pwd = reactive({ old: '', next: '', confirm: '' })
const notifyOpen = ref(false)
const unread = ref(0)
const notifications = ref<any[]>([])

const navGroups = [
  { label: '总览', items: [{ path: '/', title: '运营总览' }] },
  { label: '私钥与额度', items: [
    { path: '/keys', title: '私钥管理' },
    { path: '/quotas', title: '额度与限额' }
  ] },
  { label: '组织', items: [{ path: '/org', title: '组织与人员' }] },
  { label: '行为防护', items: [
    { path: '/rules', title: '内容规则' },
    { path: '/behaviors', title: '行为规则' },
    { path: '/events', title: '告警中心' },
    { path: '/lists', title: '黑白名单' }
  ] },
  { label: '记录', items: [
    { path: '/calls', title: '调用明细' },
    { path: '/audit', title: '操作记录' }
  ] },
  { label: '配置', items: [
    { path: '/models', title: '模型与价目' },
    { path: '/settings', title: '系统与通知' }
  ] }
]

const isLogin = computed(() => route.path === '/login')
const currentTitle = computed(() => {
  for (const group of navGroups) {
    const found = group.items.find((item) => item.path === route.path)
    if (found) return found.title
  }
  return '控制台'
})

function isActive(path: string) {
  return path === '/' ? route.path === '/' : route.path.startsWith(path)
}

async function refreshBadge() {
  try {
    const data = await api.get<any>('/overview/summary')
    pendingCount.value = data.today?.pending_events ?? 0
  } catch {
    pendingCount.value = 0
  }
}

// 站内通知：顶栏铃铛 + 未读面板（DEF-008）
async function refreshNotify() {
  if (route.path === '/login') return
  try {
    const data = await api.get<any>('/notifications?page_size=8')
    notifications.value = data.items || []
    unread.value = data.unread || 0
  } catch {
    notifications.value = []
    unread.value = 0
  }
}

function toggleNotify() {
  notifyOpen.value = !notifyOpen.value
  if (notifyOpen.value) refreshNotify()
}

async function markAllRead() {
  try {
    await api.post('/notifications/read-all', {})
    await refreshNotify()
  } catch (error) {
    toast.bad(errorText(error))
  }
}

async function openNotify(item: any) {
  try {
    if (!item.read_at) await api.post(`/notifications/${item.id}/read`, {})
  } catch {
    /* 单条已读失败不阻断跳转 */
  }
  notifyOpen.value = false
  await refreshNotify()
  router.push(item.event_no ? { path: '/events', query: { q: item.event_no } } : '/events')
}

async function onLogout() {
  await logout()
  router.push('/login')
}

async function changePassword() {
  if (!pwd.old || !pwd.next) {
    toast.bad('请填写原密码与新密码')
    return
  }
  if (pwd.next !== pwd.confirm) {
    toast.bad('两次输入的新密码不一致')
    return
  }
  saving.value = true
  try {
    await api.post('/auth/password', { old_password: pwd.old, new_password: pwd.next })
    toast.ok('密码已修改，请重新登录')
    showPassword.value = false
    await logout()
    router.push('/login')
  } catch (error) {
    toast.bad(errorText(error))
  } finally {
    saving.value = false
  }
}

let timer = 0
onMounted(() => {
  refreshBadge()
  refreshNotify()
  timer = window.setInterval(() => {
    refreshBadge()
    refreshNotify()
  }, 60000)
})
onUnmounted(() => window.clearInterval(timer))
</script>
