import { createRouter, createWebHistory } from 'vue-router'
import OverviewPage from '../features/overview/OverviewPage.vue'
import JobsPage from '../features/jobs/JobsPage.vue'
import CandidatesPage from '../features/candidates/CandidatesPage.vue'
import InterviewsPage from '../features/interviews/InterviewsPage.vue'
import LoginPage from '../features/auth/LoginPage.vue'
import CandidateHomePage from '../features/auth/CandidateHomePage.vue'
import RegistrationPage from '../features/auth/RegistrationPage.vue'
import AdminPage from '../features/admin/AdminPage.vue'
import DocumentsPage from '../features/admin/DocumentsPage.vue'
import ProfilePage from '../features/auth/ProfilePage.vue'
import { clearSession, useAuth } from '../composables/useAuth'
import { accessRedirect } from '../features/auth/access'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginPage, meta: { guest: true } },
    { path: '/register', component: RegistrationPage, meta: { guest: true } },
    { path: '/admin', component: AdminPage, meta: { admin: true } },
    { path: '/admin/documents', component: DocumentsPage, meta: { admin: true } },
    { path: '/candidate', component: CandidateHomePage },
    { path: '/', component: OverviewPage, meta: { interviewer: true } },
    { path: '/jobs', component: JobsPage, meta: { interviewer: true } },
    { path: '/jobs/new', component: JobsPage, meta: { interviewer: true, jobView: 'create' } },
    { path: '/jobs/:jobId/edit', component: JobsPage, meta: { interviewer: true, jobView: 'edit' } },
    { path: '/jobs/:jobId/weights', component: JobsPage, meta: { interviewer: true, jobView: 'weights' } },
    { path: '/jobs/:jobId', component: JobsPage, meta: { interviewer: true } },
    { path: '/candidates', component: CandidatesPage, meta: { interviewer: true } },
    { path: '/interviews', component: InterviewsPage, meta: { interviewer: true } },
    { path: '/ai', redirect: '/jobs', meta: { interviewer: true } },
    { path: '/profile', component: ProfilePage, meta: { interviewer: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  const { user, restore } = useAuth()
  try {
    await restore()
  } catch {
    if (!to.meta.guest) return '/login'
  }
  return accessRedirect(user.value, to)
})

window.addEventListener('session-expired', () => {
  clearSession()
  router.replace('/login')
})

export default router
