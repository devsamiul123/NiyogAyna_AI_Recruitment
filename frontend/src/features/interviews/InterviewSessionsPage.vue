<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useAuth } from '../../composables/useAuth.js'
import { listRecords, request } from '../../services/api.js'
const { user } = useAuth()
const sessions = ref([])
const jobs = ref([])
const candidates = ref([])
const selectedCV = ref(null)
const cvLoading = ref(false)
let cvVersion = 0
const form = ref({ job_id: '', candidate_id: '', scheduled_at: '' })
const error = ref('')
const busy = ref(false)
const loading = ref(true)
let stopped = false
const available = computed(() => candidates.value.filter((row) => row.job_id === form.value.job_id))
watch(() => form.value.job_id, () => {
  form.value.candidate_id = ''
})
watch(() => form.value.candidate_id, async (candidateId) => {
  selectedCV.value = null
  const current = ++cvVersion
  if (!candidateId) { cvLoading.value = false; return }
  cvLoading.value = true
  try {
    const value = await request('/interview-sessions/candidate-cv/' + candidateId)
    if (current === cvVersion && !stopped) selectedCV.value = value
  } catch (exception) { if (current === cvVersion && !stopped) error.value = exception.message }
  finally { if (current === cvVersion && !stopped) cvLoading.value = false }
})
async function load() {
  loading.value = true
  error.value = ''
  try {
    const values = await Promise.all([listRecords('interview-sessions'), ...(user.value.role === 'interviewer' ? [listRecords('jobs'), listRecords('candidates')] : [])])
    if (!stopped) { sessions.value = values[0]; jobs.value = values[1] || []; candidates.value = values[2] || [] }
  } catch (exception) { if (!stopped) error.value = exception.message }
  finally { if (!stopped) loading.value = false }
}
async function create() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await request('/interview-sessions', { method: 'POST', body: JSON.stringify({ ...form.value, scheduled_at: new Date(form.value.scheduled_at).toISOString() }) })
    if (!stopped) { form.value = { job_id: '', candidate_id: '', scheduled_at: '' }; await load() }
  } catch (exception) { if (!stopped) error.value = exception.message }
  finally { if (!stopped) busy.value = false }
}
onMounted(load)
onUnmounted(() => { stopped = true })
</script>

<template>
  <header class="page-header"><h1>Interview sessions</h1><p>Schedule an interview, join the room and keep the session record.</p></header>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <p v-if="loading" role="status">Loading sessions…</p>
  <div class="workspace-grid">
    <section v-if="user.role === 'interviewer'" class="panel">
      <h2>Schedule a session</h2>
      <form @submit.prevent="create"><fieldset :disabled="busy || loading || cvLoading">
        <label for="session-job">Job</label>
        <select id="session-job" v-model="form.job_id" required><option value="">Choose a job</option><option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option></select>
        <label for="session-candidate">Candidate</label>
        <select id="session-candidate" v-model="form.candidate_id" required :disabled="!form.job_id"><option value="">Choose a candidate</option><option v-for="candidate in available" :key="candidate.id" :value="candidate.id">{{ candidate.full_name }}{{ candidate.user_id ? '' : ' · account link needed' }}</option></select>
        <p v-if="form.candidate_id" class="cv-selection" role="status">{{ cvLoading ? 'Finding candidate CV…' : selectedCV?.filename ? 'CV linked automatically: ' + selectedCV.filename : 'No uniquely linked CV found. You can still schedule this candidate.' }}</p>
        <p v-if="form.candidate_id && !available.find((row) => row.id === form.candidate_id)?.user_id" class="muted">An administrator must link this candidate’s account before they can join.</p>
        <label for="session-time">Interview date and time (your local timezone)</label>
        <input id="session-time" v-model="form.scheduled_at" type="datetime-local" required />
        <button :disabled="!form.candidate_id">{{ busy ? 'Saving…' : 'Create session' }}</button>
      </fieldset></form>
    </section>
    <section class="panel"><h2>Your sessions</h2>
      <p v-if="!loading && !sessions.length">No interview sessions yet.</p>
      <article v-for="item in sessions" :key="item.id" class="record">
        <h3>{{ item.candidate_name }} · {{ item.job_title }}</h3>
        <p>{{ new Date(item.scheduled_at).toLocaleString() }} · {{ item.status.replace('_', ' ') }}</p>
        <p v-if="!item.candidate_account_linked" class="notice">Link a candidate account before both participants can join.</p>
        <RouterLink class="button secondary" :to="(user.role === 'candidate' ? '/candidate/interviews/' : '/interviews/') + item.id">{{ item.status === 'completed' ? 'Open saved session' : 'Open room' }}</RouterLink>
        <RouterLink v-if="user.role === 'interviewer' && item.status === 'completed'" class="button secondary" :to="'/interview-analysis/' + item.id">Analyze interview</RouterLink>
      </article>
      <button class="secondary" :disabled="loading" @click="load">Refresh sessions</button>
    </section>
  </div>
</template>
