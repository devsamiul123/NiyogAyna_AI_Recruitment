<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listRecords } from '../../shared/services/api.js'
import { useAISelection } from '../../shared/ai/useAISelection.js'
import { useInterviewAnalysis } from './analysis/useInterviewAnalysis.js'
import InterviewAnalysisWorkflow from './analysis/InterviewAnalysisWorkflow.vue'
import InterviewAnalysisSummary from './analysis/InterviewAnalysisSummary.vue'
import DetailsDrawer from '../../shared/components/DetailsDrawer.vue'
import AssessmentComparison from './assessments/AssessmentComparison.vue'
import AssessmentReport from './assessments/AssessmentReport.vue'
import './analysis/post-interview.css'

const route = useRoute(),
  router = useRouter(),
  analysis = useInterviewAnalysis()
const { workspace, loading, error } = analysis
const jobs = ref([]), jobId = ref(''), refreshKey = ref(0)
const ai = useAISelection()
const settings = computed(() => ai.selection())
const canProcess = computed(() => ai.ready.value)
let stopped = false
watch(
  () => route.params.interviewId,
  async (id) => {
    await analysis.load(id)
    if (workspace.value && id === route.params.interviewId) jobId.value = workspace.value.job_id
  },
  { immediate: true },
)
function selectJob() {
  router.push('/analysis-reports')
  analysis.load('')
}
function view(id) {
  router.push('/analysis-reports/' + id)
}
function closeDetails() {
  router.push('/analysis-reports')
}
function refreshDetails() {
  refreshKey.value++
  if (workspace.value) analysis.refresh()
}
onMounted(async () => {
  try {
    const rows = await listRecords('jobs')
    if (!stopped) {
      jobs.value = rows
      if (!route.params.interviewId && !jobId.value) jobId.value = rows[0]?.id || ''
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  }
})
onUnmounted(() => {
  stopped = true
  analysis.stop()
})
</script>

<template>
  <div class="post-interview-page">
    <header class="page-header">
      <h1>Interview analysis &amp; reports</h1>
      <p class="muted">
        Analyze completed interviews in one run, track five steps and review each candidate in one compact summary.
      </p>
    </header>
    <section v-if="jobs.length" class="panel">
      <label
        >Job<select v-model="jobId" @change="selectJob">
          <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select></label
      >
    </section>
    <p v-if="!jobs.length" class="panel muted">Create a job to view interview analysis and reports.</p>
    <p v-if="jobId && !canProcess" class="muted">Choose an available text model in the sidebar.</p>
    <InterviewAnalysisWorkflow :job-id="jobId" :settings="settings" :can-process="canProcess" @view="view" @updated="refreshDetails" />
    <AssessmentComparison :job-id="jobId" :refresh-key="refreshKey" @view="view" />
    <DetailsDrawer
      :open="Boolean(route.params.interviewId)"
      title="Interview analysis details"
      @close="closeDetails"
    >
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-if="loading" class="muted" role="status">Loading saved findings...</p>
      <div v-if="workspace" class="analysis-compact"
        ><header class="analysis-heading">
          <div>
            <h2>{{ workspace.candidate_name }}</h2>
            <p>{{ workspace.job_title }} · All interview findings</p>
          </div>
          <RouterLink class="button secondary" :to="'/interviews/' + workspace.interview_id"
            >Open saved room</RouterLink
          >
        </header>
        <p v-if="workspace.transcript_error" class="notice">{{ workspace.transcript_error }}</p>
        <p v-if="workspace.review_required" class="notice">
          This older transcript has mixed speakers. Correct them in the saved interview room.
        </p>
        <InterviewAnalysisSummary :workspace="workspace" />
        <AssessmentReport :interview-id="workspace.interview_id" :refresh-key="refreshKey" />
      </div>
    </DetailsDrawer>
  </div>
</template>
