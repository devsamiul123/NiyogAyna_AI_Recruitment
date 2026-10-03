import { createRouter, createWebHistory } from 'vue-router'
import OverviewPage from '../features/overview/OverviewPage.vue'
import JobsPage from '../features/jobs/JobsPage.vue'
import CandidatesPage from '../features/candidates/CandidatesPage.vue'
import InterviewsPage from '../features/interviews/InterviewsPage.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', component: OverviewPage },
    { path: '/jobs', component: JobsPage },
    { path: '/candidates', component: CandidatesPage },
    { path: '/interviews', component: InterviewsPage },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})
