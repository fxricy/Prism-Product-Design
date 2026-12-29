import { reactive } from 'vue'
import { api, setCsrf } from '../api/client'

export interface SessionState {
  ready: boolean
  username: string
  envLabel: string
  mustChangePassword: boolean
  csrf: string
  lastLogin: string | null
}

export const session = reactive<SessionState>({
  ready: false,
  username: '',
  envLabel: 'demo',
  mustChangePassword: false,
  csrf: '',
  lastLogin: null
})

export async function bootstrap(): Promise<boolean> {
  try {
    const data = await api.get<any>('/auth/me')
    session.username = data.username
    session.envLabel = data.env_label || 'demo'
    session.mustChangePassword = !!data.must_change_password
    session.csrf = data.csrf_token
    session.lastLogin = data.last_login_at
    setCsrf(data.csrf_token)
    session.ready = true
    return true
  } catch {
    session.ready = true
    session.username = ''
    return false
  }
}

export async function login(username: string, password: string) {
  const data = await api.post<any>('/auth/login', { username, password })
  session.username = data.username
  session.csrf = data.csrf_token
  session.mustChangePassword = !!data.must_change_password
  session.envLabel = data.env_label || 'demo'
  setCsrf(data.csrf_token)
  return data
}

export async function logout() {
  try {
    await api.post('/auth/logout')
  } finally {
    session.username = ''
    setCsrf('')
  }
}

export function clearSession() {
  session.username = ''
  session.csrf = ''
  setCsrf('')
}
