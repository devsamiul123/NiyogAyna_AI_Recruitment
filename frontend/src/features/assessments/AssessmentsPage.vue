<script setup>
import { onMounted, ref, watch } from 'vue'
import { listRecords } from '../../services/api.js'
import { useAssessments } from '../../composables/useAssessments.js'
import AssessmentDetails from './AssessmentDetails.vue'
import CandidateComparison from './CandidateComparison.vue'
import './assessments.css'
import BulkReviewList from '../../components/BulkReviewList.vue'
import DetailsDrawer from '../../components/DetailsDrawer.vue'

const jobs = ref([])
const jobId = ref('')
const interviews = ref([])
const interviewId = ref('')
const listError = ref('')
const listLoading = ref(false)
let requestVersion = 0
const { workspace, loading, error, load } = useAssessments()

async function refreshSaved() {
  const targetJob = jobId.value,
    targetInterview = interviewId.value
  try {
    if (targetInterview) await load(targetInterview)
    const rows = targetJob ? await listRecords(`assessments/jobs/${targetJob}/interviews`) : []
    if (jobId.value === targetJob) interviews.value = rows
  } catch (exception) {
    if (jobId.value === targetJob) listError.value = exception.message
  }
}

async function loadInterviews() {
  const version = ++requestVersion
  interviews.value = []
  interviewId.value = ''
  load('')
  listError.value = ''
  listLoading.value = false
  if (!jobId.value) return
  listLoading.value = true
  try {
    const rows = await listRecords(`assessments/jobs/${jobId.value}/interviews`)
    if (version === requestVersion) interviews.value = rows
  } catch (exception) {
    if (version === requestVersion) listError.value = exception.message
  } finally {
    if (version === requestVersion) listLoading.value = false
  }
}
watch(jobId, loadInterviews)
watch(interviewId, load)
onMounted(async () => {
  try {
    jobs.value = await listRecords('jobs')
  } catch (exception) {
    listError.value = exception.message
  }
})
</script>

<template>
  <header class="page-header">
    <p class="eyebrow">ASSESSMENT & REPORTING</p>
    <h1>Candidate assessments</h1>
    <p class="muted">
      Combine saved screening and interview evidence for this job. Each interview round has its own
      assessment.
    </p>
  </header>
  <section class="panel assessment-controls">
    <label
      >Job<select v-model="jobId">
        <option value="">Choose a job</option>
        <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
      </select></label
    >
  </section>
  <BulkReviewList :job-id="jobId" kind="assessment" @view="interviewId = $event" @updated="refreshSaved" />
  <p v-if="listError" class="notice error" role="alert">{{ listError }}</p>
  <p v-if="listLoading" class="notice" role="status">Loading interviews…</p>
  <CandidateComparison :job-id="jobId" :interviews="interviews" @view="interviewId = $event" />
  <p v-if="!listLoading && jobId && !interviews.length" class="notice">
    No completed interviews for this job yet. Complete an interview or generate a scored dummy interview.
  </p>
  <DetailsDrawer
    :open="Boolean(interviewId)"
    title="Assessment & report details"
    close-label="Close assessment details"
    @close="interviewId = ''"
  >
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading" class="notice" role="status">Loading evidence…</p>
    <section v-if="workspace" class="assessment-workspace">
      <p v-if="workspace.error" class="notice">
        {{ workspace.error }}
        <RouterLink :to="'/interview-analysis/' + interviewId">Open interview analysis</RouterLink
        ><span> or </span><RouterLink to="/scoring">open CV scoring</RouterLink>.
      </p>
      <div class="panel assessment-heading">
        <div>
          <strong>{{ workspace.saved ? 'Saved assessment' : 'Live preview' }}</strong>
          <p v-if="workspace.saved" class="muted">
            Saved {{ new Date(workspace.saved.saved_at).toLocaleString()
            }}<span v-if="workspace.saved.stale"> · Outdated: source evidence changed</span>
          </p>
          <p v-else class="muted">
            Review the evidence. Use Process in the list above to save one assessment or a batch.
          </p>
        </div>
      </div>
      <p v-if="workspace.saved?.stale" class="notice">
        The saved snapshot is outdated. Complete current prerequisites and update before comparing or
        exporting.
      </p>
      <div v-if="workspace.saved && !workspace.saved.stale" class="panel assessment-heading">
        <div>
          <strong>Candidate report</strong>
          <p class="muted">
            Standalone HTML with all evidence. Open it and use the browser Print / Save as PDF command.
          </p>
        </div>
        <div class="actions">
          <a
            class="button secondary"
            :href="'/api/v1/assessments/interviews/' + interviewId + '/report'"
            target="_blank"
            rel="noopener"
            >Open printable report</a
          ><a
            class="button secondary"
            :href="'/api/v1/assessments/interviews/' + interviewId + '/report?download=true'"
            >Download HTML</a
          >
        </div>
      </div>
      <AssessmentDetails
        v-if="workspace.preview || workspace.saved"
        :result="
          workspace.saved && !workspace.saved.stale
            ? workspace.saved.result
            : workspace.preview || workspace.saved.result
        "
      />
    </section>
  </DetailsDrawer>
</template>
