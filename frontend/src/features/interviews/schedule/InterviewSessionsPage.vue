<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAuth } from '../../../shared/auth/useAuth.js'
import { request } from '../../../shared/services/api.js'
import InterviewPlanner from './InterviewPlanner.vue'
import InterviewSessionList from './InterviewSessionList.vue'
import SyntheticTranscripts from './SyntheticTranscripts.vue'
const route = useRoute()
const { user } = useAuth()
const sessions = ref([])
const jobs = ref([])
const jobId = ref('')
const ranked = ref([])
const candidates = ref([])
const cohortStale = ref(false)
const error = ref('')
const loading = ref(true)
const planLoading = ref(false)
const busy = ref(false)
const deleteBusy = ref(false)
const planner = ref(null)
const interviewer = computed(() => user.value?.role === 'interviewer')
const job = computed(() => jobs.value.find(row => row.id === jobId.value))
let stopped = false
let planVersion = 0
let sessionVersion = 0

async function listAll(path, key = null) {
  const rows = []
  for (let offset = 0; !stopped; offset += 100) {
    const data = await request(path + (path.includes('?') ? '&' : '?') + 'limit=100&offset=' + offset)
    const page = key ? data[key] || [] : data
    rows.push(...page)
    if (page.length < 100) break
  }
  return rows
}
async function loadSessions() {
  const current = ++sessionVersion
  try {
    const rows = jobId.value ? await listAll('/interviews/sessions?job_id=' + jobId.value) : []
    if (!stopped && current === sessionVersion) sessions.value = rows
  } catch (exception) {
    if (!stopped && current === sessionVersion) error.value = exception.message
  }
}
async function loadPlan() {
  const current = ++planVersion
  const id = jobId.value
  ranked.value = candidates.value = []
  cohortStale.value = false
  error.value = ''
  if (!id || !interviewer.value) { planLoading.value = false; return }
  planLoading.value = true
  try {
    const [applicants, ranks] = await Promise.all([
      listAll('/candidates?job_id=' + id), listAll('/cv-workspace/screening/jobs/' + id + '/ranking', 'candidates'),
    ])
    if (!stopped && current === planVersion) {
      candidates.value = applicants
      ranked.value = [...new Map(ranks.map(row => [row.id, row])).values()]
      cohortStale.value = ranks.some(row => row.stale) || job.value?.approved_version !== job.value?.current_version
    }
  } catch (exception) {
    if (!stopped && current === planVersion) error.value = exception.message
  } finally {
    if (!stopped && current === planVersion) planLoading.value = false
  }
}
function updateContact(cvId, contact) {
  ranked.value = ranked.value.map(row => row.cv_id === cvId ? { ...row, contact } : row)
}
async function scheduled() {
  await Promise.all([loadSessions(), loadPlan()])
}
async function deleted() {
  await scheduled()
  await planner.value?.refreshHistory()
}
watch(jobId, () => { sessions.value = []; loadPlan(); loadSessions() })
onMounted(async () => {
  try {
    const [rows, catalog] = await Promise.all([
      listAll('/interviews/sessions'), interviewer.value ? listAll('/jobs') : Promise.resolve([]),
    ])
    if (stopped) return
    sessions.value = rows
    jobs.value = interviewer.value ? catalog : [...new Map(rows.map(row => [row.job_id, { id: row.job_id, title: row.job_title }])).values()]
    jobId.value = jobs.value.some(row => row.id === route.query?.job) ? route.query.job : jobs.value[0]?.id || ''
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) loading.value = false
  }
})
onUnmounted(() => { stopped = true; planVersion++; sessionVersion++ })
</script>
<template>
  <div class="interview-workspace">
    <header class="page-header interview-planning-header">
      <div><h1>Interviews</h1><p>{{ interviewer ? 'Schedule sessions, send invitations and track delivery in one place.' : 'View your scheduled interviews and join the room.' }}</p></div>
      <div class="interview-job-picker">
        <label for="session-job">Job</label>
        <select id="session-job" v-model="jobId" :disabled="busy || deleteBusy || loading">
          <option v-for="row in jobs" :key="row.id" :value="row.id">{{ row.title }}</option>
        </select>
      </div>
    </header>
    <p v-if="error" class="notice error" role="alert">{{ error }} <button class="secondary" @click="scheduled">Refresh</button></p>
    <p v-if="loading || planLoading" role="status">Loading interview workspace...</p>
    <InterviewPlanner
      v-if="interviewer && job" :key="job.id" ref="planner"
      :job-id="job.id" :job-title="job.title" :candidates="ranked" :manual-candidates="candidates"
      :sessions="sessions" :stale="cohortStale" :catalog-loading="planLoading || deleteBusy"
      @contact-saved="updateContact" @scheduled="scheduled" @busy-change="busy = $event"
    >
      <template #generator><SyntheticTranscripts :job-id="String(job.id)" :revision="sessions.map(row => [row.id, row.status, row.cv_id, row.scheduled_at, row.interviewer_joined_at, row.candidate_joined_at].join(':')).join(',')" @updated="deleted" /></template>
      <template #sessions><InterviewSessionList :sessions="sessions" :job-id="jobId" :role="user.role" :loading="loading" :busy="busy" @deleted="deleted" @busy-change="deleteBusy = $event" /></template>
    </InterviewPlanner>
    <template v-else>
      <p v-if="!loading && !jobs.length" class="notice">No jobs with interviews available.</p>
      <InterviewSessionList :sessions="sessions" :job-id="jobId" :role="user.role" :loading="loading" :busy="busy" @deleted="deleted" @busy-change="deleteBusy = $event" />
    </template>
  </div>
</template>
