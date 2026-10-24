import { createRouter, createWebHistory } from 'vue-router'
import { routes } from './routes.js'
import { clearSession, useAuth } from '../shared/auth/useAuth'
import { accessRedirect } from '../shared/auth/access'

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (to.meta.interviewRoom) return
  const { user, restore } = useAuth()
  try {
    await restore()
  } catch {
    if (!to.meta.guest && !to.meta.public) return { path: '/login', query: { next: to.fullPath } }
  }
  return accessRedirect(user.value, to)
})

window.addEventListener('session-expired', () => {
  clearSession()
  router.replace({ path: '/login', query: { next: router.currentRoute.value.fullPath } })
})

export default router
