import { createApp } from 'vue'
import App from './App.vue'
import { router } from './router'
import { setUnauthorizedHandler } from './api/client'
import { clearSession } from './composables/session'
import './styles/app.css'

setUnauthorizedHandler(() => {
  clearSession()
  if (window.location.pathname !== '/login') window.location.assign('/login')
})

createApp(App).use(router).mount('#app')
