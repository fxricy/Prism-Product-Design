<template>
  <div class="login-wrap">
    <div class="login-card">
      <div class="login-brand">
        <div class="brand-mark">T</div>
        <div>
          <div style="font-size: 14.5px; font-weight: 600">Token 治理控制台</div>
          <div class="aux-3">001-LiteLLM-Token</div>
        </div>
      </div>
      <h1>登录</h1>
      <p class="sub">管理员账号由部署脚本初始化，首次登录需要修改初始密码。</p>
      <form class="stack" style="gap: 16px" @submit.prevent="onSubmit">
        <div class="field">
          <label>用户名</label>
          <input v-model="form.username" class="input" autocomplete="username" placeholder="admin" />
        </div>
        <div class="field">
          <label>密码</label>
          <input v-model="form.password" class="input" type="password" autocomplete="current-password" placeholder="请输入密码" />
          <span v-if="error" class="error">{{ error }}</span>
        </div>
        <button class="btn primary" type="submit" :disabled="loading">{{ loading ? '登录中…' : '登录' }}</button>
      </form>
      <div class="login-foot">
        调用入口与控制台分离部署：控制台 :8080，OpenAI 兼容入口 :4000/v1。<br />
        登录失败 5 次将锁定账号 10 分钟。
      </div>
    </div>
    <UiToasts />
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import UiToasts from '../components/UiToasts.vue'
import { login } from '../composables/session'
import { errorText } from '../composables/toast'

const router = useRouter()
const route = useRoute()
const form = reactive({ username: 'admin', password: '' })
const loading = ref(false)
const error = ref('')

async function onSubmit() {
  if (!form.username || !form.password) {
    error.value = '请输入用户名与密码'
    return
  }
  loading.value = true
  error.value = ''
  try {
    await login(form.username, form.password)
    const target = (route.query.redirect as string) || '/'
    router.push(target)
  } catch (err) {
    error.value = errorText(err)
  } finally {
    loading.value = false
  }
}
</script>
