import { createRouter, createWebHistory } from 'vue-router'
import { session, bootstrap } from './composables/session'

const routes = [
  { path: '/login', component: () => import('./pages/LoginPage.vue'), meta: { public: true } },
  { path: '/', component: () => import('./pages/OverviewPage.vue') },
  { path: '/keys', component: () => import('./pages/KeysPage.vue') },
  { path: '/quotas', component: () => import('./pages/QuotasPage.vue') },
  { path: '/org', component: () => import('./pages/OrgPage.vue') },
  { path: '/rules', component: () => import('./pages/RulesPage.vue') },
  { path: '/behaviors', component: () => import('./pages/BehaviorsPage.vue') },
  { path: '/events', component: () => import('./pages/EventsPage.vue') },
  { path: '/lists', component: () => import('./pages/ListsPage.vue') },
  { path: '/calls', component: () => import('./pages/CallsPage.vue') },
  { path: '/audit', component: () => import('./pages/AuditPage.vue') },
  { path: '/models', component: () => import('./pages/ModelsPage.vue') },
  { path: '/settings', component: () => import('./pages/SettingsPage.vue') },
  { path: '/:pathMatch(.*)*', redirect: '/' }
]

export const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (!session.ready) await bootstrap()
  if (to.meta.public) {
    if (session.username && to.path === '/login') return '/'
    return true
  }
  if (!session.username) return { path: '/login', query: { redirect: to.fullPath } }
  return true
})
