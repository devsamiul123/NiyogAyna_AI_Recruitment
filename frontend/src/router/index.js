import { createRouter, createWebHistory } from 'vue-router'
import OverviewPage from '../features/overview/OverviewPage.vue'
import JobsPage from '../features/jobs/JobsPage.vue'
import CandidatesPage from '../features/candidates/CandidatesPage.vue'
import InterviewSessionsPage from '../features/interviews/InterviewSessionsPage.vue'
import InterviewRoomPage from '../features/interviews/InterviewRoomPage.vue'
import InterviewEntry from '../features/interviews/InterviewEntry.vue'
import PublicAccessPage from '../features/admin/PublicAccessPage.vue'
import PostInterviewPage from '../features/post_interview/PostInterviewPage.vue'
import LoginPage from '../features/auth/LoginPage.vue'
import CandidateHomePage from '../features/auth/CandidateHomePage.vue'
import RegistrationPage from '../features/auth/RegistrationPage.vue'
import AdminPage from '../features/admin/AdminPage.vue'
import ProcessingLimitsPage from '../features/admin/ProcessingLimitsPage.vue'
import OfficeCalendarPage from '../features/admin/OfficeCalendarPage.vue'
import DocumentsPage from '../features/admin/DocumentsPage.vue'
import DiagramsPage from '../features/admin/DiagramsPage.vue'
import ProfilePage from '../features/auth/ProfilePage.vue'
import PublishingPage from '../features/publishing/PublishingPage.vue'
import ApplyPage from '../features/applications/ApplyPage.vue'
import CandidateJobsPage from '../features/applications/CandidateJobsPage.vue'
import SyntheticCVPage from '../features/cvs/SyntheticCVPage.vue'
import CVLibraryPage from '../features/cvs/CVLibraryPage.vue'
import ApplicationsPage from '../features/applications/ApplicationsPage.vue'
import { clearSession, useAuth } from '../composables/useAuth'
import { accessRedirect } from '../features/auth/access'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: LoginPage, meta: { guest: true } },
    { path: '/register', component: RegistrationPage, meta: { guest: true } },
    { path: '/admin', component: AdminPage, meta: { admin: true } },
    { path: '/admin/processing-limits', component: ProcessingLimitsPage, meta: { admin: true } },
    { path: '/admin/office-calendar', component: OfficeCalendarPage, meta: { admin: true } },
    { path: '/admin/public-access', component: PublicAccessPage, meta: { admin: true } },
    { path: '/admin/documents', component: DocumentsPage, meta: { admin: true } },
    { path: '/admin/diagrams', component: DiagramsPage, meta: { admin: true } },
    { path: '/candidate', component: CandidateHomePage },
    { path: '/apply', component: ApplyPage, meta: { public: true } },
    { path: '/candidate/jobs', component: CandidateJobsPage, meta: { candidate: true } },
    { path: '/candidate/jobs/:jobId', component: CandidateJobsPage, meta: { candidate: true } },
    { path: '/candidate/applications', component: ApplicationsPage, meta: { candidate: true } },
    { path: '/candidate/applications/:applicationId', component: ApplicationsPage, meta: { candidate: true } },
    { path: '/', component: OverviewPage, meta: { interviewer: true } },
    { path: '/jobs', component: JobsPage, meta: { interviewer: true } },
    { path: '/jobs/new', component: JobsPage, meta: { interviewer: true, jobView: 'create' } },
    { path: '/jobs/:jobId/edit', component: JobsPage, meta: { interviewer: true, jobView: 'edit' } },
    { path: '/jobs/:jobId/weights', component: JobsPage, meta: { interviewer: true, jobView: 'weights' } },
    { path: '/jobs/:jobId/publish', component: PublishingPage, meta: { interviewer: true } },
    { path: '/jobs/:jobId', component: JobsPage, meta: { interviewer: true } },
    { path: '/synthetic-cvs', redirect: '/cv-library' },
    { path: '/dummy-job-apply', redirect: '/cv-library' },
    { path: '/cv-library/:jobId/dummy-applications', component: SyntheticCVPage, props: true, meta: { interviewer: true } },
    { path: '/scoring', redirect: '/cv-library', meta: { interviewer: true } },
    { path: '/scoring/:jobId', redirect: to => ({ path: '/cv-library/' + to.params.jobId, query: { ...to.query, view: 'ranking' } }), meta: { interviewer: true } },
    { path: '/cv-library', component: CVLibraryPage, meta: { interviewer: true } },
    { path: '/cv-library/:jobId', component: CVLibraryPage, meta: { interviewer: true } },
    { path: '/candidates', component: CandidatesPage, meta: { interviewer: true } },
    { path: '/interviews', component: InterviewSessionsPage, meta: { interviewer: true } },
    { path: '/interview-analysis', component: PostInterviewPage, meta: { interviewer: true } },
    { path: '/assessments', redirect: '/interview-analysis', meta: { interviewer: true } },
    { path: '/interview-analysis/:interviewId', component: PostInterviewPage, meta: { interviewer: true } },
    { path: '/interviews/:sessionId', component: InterviewEntry, meta: { public: true, interviewRoom: true } },
    { path: '/candidate/interviews', component: InterviewSessionsPage, meta: { candidate: true } },
    { path: '/candidate/interviews/:sessionId', component: InterviewRoomPage, meta: { candidate: true } },
    { path: '/ai', redirect: '/jobs', meta: { interviewer: true } },
    { path: '/profile', component: ProfilePage, meta: { interviewer: true } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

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
