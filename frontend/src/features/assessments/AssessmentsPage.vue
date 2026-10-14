<script setup>
import { onMounted, ref, watch } from 'vue'
import { listRecords } from '../../services/api.js'
import { useAssessments } from '../../composables/useAssessments.js'
import AssessmentDetails from './AssessmentDetails.vue'
import CandidateComparison from './CandidateComparison.vue'
import './assessments.css'

const jobs = ref([])
const jobId = ref('')
const interviews = ref([])
const interviewId = ref('')
const listError = ref('')
const listLoading = ref(false)
let requestVersion = 0
const { workspace, loading, saving, error, load, save } = useAssessments()

async function saveAndRefresh() {
  await save()
  if (!error.value && workspace.value?.saved) {
    const row = interviews.value.find(item => item.interview_id === interviewId.value)
    if (row) row.assessment_id = workspace.value.saved.id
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
  try { jobs.value = await listRecords('jobs') } catch (exception) { listError.value = exception.message }
})
</script>

<template>
  <header class="page-header"><p class="eyebrow">ASSESSMENT & REPORTING</p><h1>Candidate assessments</h1><p class="muted">Combine saved screening and interview evidence for this job. Each interview round has its own assessment.</p></header>
  <section class="panel assessment-controls"><label>Job<select v-model="jobId" :disabled="saving"><option value="">Choose a job</option><option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option></select></label><label>Candidate / completed round<select v-model="interviewId" :disabled="!jobId || saving || listLoading"><option value="">Choose a completed interview</option><option v-for="row in interviews" :key="row.interview_id" :value="row.interview_id">{{ row.name }} · {{ new Date(row.scheduled_at).toLocaleString() }}{{ row.synthetic ? ' · Dummy' : '' }}{{ row.assessment_id ? ' · Saved' : '' }}</option></select></label><button type="button" class="secondary" :disabled="!interviewId || loading || saving" @click="load(interviewId)">Refresh sources</button></section>
  <p v-if="listError || error" class="notice error" role="alert">{{ listError || error }}</p>
  <p v-if="loading || listLoading" class="notice" role="status">Loading evidence…</p>
  <CandidateComparison :job-id="jobId" :interviews="interviews" />
  <p v-if="!listLoading && jobId && !interviews.length" class="notice">No completed interviews for this job yet. Complete an interview or generate a scored dummy interview.</p>
  <section v-if="workspace" class="assessment-workspace">
    <p v-if="workspace.error" class="notice">{{ workspace.error }} <RouterLink :to="'/interview-analysis/' + interviewId">Open interview analysis</RouterLink><span> or </span><RouterLink to="/scoring">open CV scoring</RouterLink>.</p>
    <div class="panel assessment-heading"><div><strong>{{ workspace.saved ? 'Saved assessment' : 'Live preview' }}</strong><p v-if="workspace.saved" class="muted">Saved {{ new Date(workspace.saved.saved_at).toLocaleString() }}<span v-if="workspace.saved.stale"> · Outdated: source evidence changed</span></p><p v-else class="muted">Review the evidence, then save this assessment.</p></div><button type="button" :disabled="!workspace.preview || saving" @click="saveAndRefresh">{{ saving ? 'Saving…' : workspace.saved ? 'Update from current evidence' : 'Save assessment' }}</button></div>
    <p v-if="workspace.saved?.stale" class="notice">The saved snapshot is outdated. Complete current prerequisites and update before comparing or exporting.</p>
    <div v-if="workspace.saved && !workspace.saved.stale" class="panel assessment-heading"><div><strong>Candidate report</strong><p class="muted">Standalone HTML with all evidence. Open it and use the browser Print / Save as PDF command.</p></div><div class="actions"><a class="button secondary" :href="'/api/v1/assessments/interviews/' + interviewId + '/report'" target="_blank" rel="noopener">Open printable report</a><a class="button secondary" :href="'/api/v1/assessments/interviews/' + interviewId + '/report?download=true'">Download HTML</a></div></div>
    <AssessmentDetails v-if="workspace.preview || workspace.saved" :result="workspace.preview || workspace.saved.result" />
  </section>
</template>
