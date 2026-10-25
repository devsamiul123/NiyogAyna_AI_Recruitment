import OverviewPage from '../features/overview/OverviewPage.vue'
import JobsPage from '../features/jobs/JobsPage.vue'
import CandidatesPage from '../features/candidates/CandidatesPage.vue'
import InterviewSessionsPage from '../features/interviews/schedule/InterviewSessionsPage.vue'
import InterviewRoomPage from '../features/interviews/room/InterviewRoomPage.vue'
import InterviewEntry from '../features/interviews/room/InterviewEntry.vue'
import PublicAccessPage from '../features/admin/public_access/PublicAccessPage.vue'
import AnalysisReportsPage from '../features/analysis_reports/AnalysisReportsPage.vue'
import LoginPage from '../shared/auth/LoginPage.vue'
import AccountPage from '../features/candidate_portal/AccountPage.vue'
import RegistrationPage from '../shared/auth/RegistrationPage.vue'
import AccountsPage from '../features/admin/accounts/AccountsPage.vue'
import ProcessingLimitsPage from '../features/admin/processing_limits/ProcessingLimitsPage.vue'
import OfficeCalendarPage from '../features/admin/office_calendar/OfficeCalendarPage.vue'
import DocumentsPage from '../features/admin/company_documents/DocumentsPage.vue'
import WorkflowDiagramsPage from '../features/admin/workflow_diagrams/WorkflowDiagramsPage.vue'
import ProfilePage from '../shared/auth/ProfilePage.vue'
import PublishingPage from '../features/jobs/publishing/PublishingPage.vue'
import ApplyPage from '../features/candidate_portal/ApplyPage.vue'
import CandidateJobsPage from '../features/candidate_portal/CandidateJobsPage.vue'
import SyntheticCVPage from '../features/cv_workspace/collection/SyntheticCVPage.vue'
import CVWorkspacePage from '../features/cv_workspace/CVWorkspacePage.vue'
import ApplicationsPage from '../features/candidate_portal/ApplicationsPage.vue'
import RequirementAdvisorPage from '../features/jobs/feasibility/RequirementAdvisorPage.vue'

export const routes = [
  { path: '/login', name: 'login', component: LoginPage, meta: { guest: true } },
  { path: '/register', name: 'register', component: RegistrationPage, meta: { guest: true } },
  { path: '/admin', name: 'admin-accounts', component: AccountsPage, meta: { admin: true } },
  { path: '/admin/processing-limits', name: 'admin-processing-limits', component: ProcessingLimitsPage, meta: { admin: true } },
  { path: '/admin/office-calendar', name: 'admin-office-calendar', component: OfficeCalendarPage, meta: { admin: true } },
  { path: '/admin/public-access', name: 'admin-public-access', component: PublicAccessPage, meta: { admin: true } },
  { path: '/admin/documents', name: 'admin-company-documents', component: DocumentsPage, meta: { admin: true } },
  { path: '/admin/workflow-diagrams', name: 'admin-workflow-diagrams', alias: '/admin/diagrams', component: WorkflowDiagramsPage, meta: { admin: true } },
  { path: '/candidate', name: 'candidate-account', component: AccountPage },
  { path: '/apply', name: 'apply', component: ApplyPage, meta: { public: true } },
  { path: '/candidate/jobs', name: 'candidate-jobs', component: CandidateJobsPage, meta: { candidate: true } },
  { path: '/candidate/jobs/:jobId', name: 'candidate-job', component: CandidateJobsPage, meta: { candidate: true } },
  { path: '/candidate/applications', name: 'candidate-applications', component: ApplicationsPage, meta: { candidate: true } },
  { path: '/candidate/applications/:applicationId', name: 'candidate-application', component: ApplicationsPage, meta: { candidate: true } },
  { path: '/', name: 'overview', component: OverviewPage, meta: { interviewer: true } },
  { path: '/jobs', name: 'jobs', component: JobsPage, meta: { interviewer: true } },
  { path: '/jobs/new', name: 'job-create', component: JobsPage, meta: { interviewer: true, jobView: 'create' } },
  { path: '/jobs/:jobId/edit', name: 'job-edit', component: JobsPage, meta: { interviewer: true, jobView: 'edit' } },
  { path: '/jobs/:jobId/weights', name: 'job-weights', component: JobsPage, meta: { interviewer: true, jobView: 'weights' } },
  { path: '/jobs/:jobId/publish', name: 'job-publishing', component: PublishingPage, meta: { interviewer: true } },
  { path: '/jobs/:jobId/feasibility', name: 'job-requirement-advisor', component: RequirementAdvisorPage, meta: { interviewer: true } },
  { path: '/jobs/:jobId', name: 'job-details', component: JobsPage, meta: { interviewer: true } },
  { path: '/synthetic-cvs', redirect: '/cv-workspace' },
  { path: '/dummy-job-apply', redirect: '/cv-workspace' },
  { path: '/cv-workspace/:jobId/synthetic-applications', name: 'synthetic-applications', alias: ['/cv-workspace/:jobId/dummy-applications', '/cv-library/:jobId/dummy-applications'], component: SyntheticCVPage, props: true, meta: { interviewer: true } },
  { path: '/scoring', redirect: '/cv-workspace', meta: { interviewer: true } },
  { path: '/scoring/:jobId', redirect: to => ({ path: '/cv-workspace/' + to.params.jobId, query: { ...to.query, view: 'ranking' } }), meta: { interviewer: true } },
  { path: '/cv-workspace', name: 'cv-workspace', alias: '/cv-library', component: CVWorkspacePage, meta: { interviewer: true } },
  { path: '/cv-workspace/:jobId', name: 'cv-workspace-job', alias: '/cv-library/:jobId', component: CVWorkspacePage, meta: { interviewer: true } },
  { path: '/candidates', name: 'candidates', component: CandidatesPage, meta: { interviewer: true } },
  { path: '/interviews', name: 'interview-schedule', component: InterviewSessionsPage, meta: { interviewer: true } },
  { path: '/analysis-reports', name: 'analysis-reports', alias: '/interview-analysis', component: AnalysisReportsPage, meta: { interviewer: true } },
  { path: '/assessments', redirect: '/analysis-reports', meta: { interviewer: true } },
  { path: '/analysis-reports/:interviewId', name: 'analysis-report-details', alias: '/interview-analysis/:interviewId', component: AnalysisReportsPage, meta: { interviewer: true } },
  { path: '/interviews/:sessionId', name: 'interview-entry', component: InterviewEntry, meta: { public: true, interviewRoom: true } },
  { path: '/candidate/interviews', name: 'candidate-interviews', component: InterviewSessionsPage, meta: { candidate: true } },
  { path: '/candidate/interviews/:sessionId', name: 'candidate-interview-room', component: InterviewRoomPage, meta: { candidate: true } },
  { path: '/ai', redirect: '/jobs', meta: { interviewer: true } },
  { path: '/profile', name: 'profile', component: ProfilePage, meta: { interviewer: true } },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]
