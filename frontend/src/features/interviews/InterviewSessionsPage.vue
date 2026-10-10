<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useAuth } from '../../composables/useAuth.js'
import { listRecords, request } from '../../services/api.js'
const { user } = useAuth()
const sessions = ref([])
const jobs = ref([])
const candidates = ref([])
const cvs = ref([])
const cvLoading = ref(false)
let cvVersion = 0
const form = ref({ job_id: '', candidate_id: '', cv_id: '', scheduled_at: '' })
const error = ref('')
const busy = ref(false)
const loading = ref(true)
let stopped = false
const available = computed(() => candidates.value.filter((row) => row.job_id === form.value.job_id))
watch(() => form.value.job_id, async (jobId) => {
  form.value.candidate_id = ''
  form.value.cv_id = ''
  cvs.value = []
  const current = ++cvVersion
  if (!jobId) { cvLoading.value = false; return }
  cvLoading.value = true
  try {
    const files = []
    for (let offset = 0; ; offset += 100) {
      const value = await request('/cvs/jobs/' + jobId + '?limit=100&offset=' + offset)
      if (current !== cvVersion || stopped) return
      files.push(...value.files)
      if (files.length >= value.file_count) break
    }
    cvs.value = files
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
    await request('/interview-sessions', { method: 'POST', body: JSON.stringify({ ...form.value, cv_id: form.value.cv_id || null, scheduled_at: new Date(form.value.scheduled_at).toISOString() }) })
    if (!stopped) { form.value = { job_id: '', candidate_id: '', cv_id: '', scheduled_at: '' }; await load() }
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
        <p class="muted">The candidate needs an explicitly linked candidate account to join. Candidate applications provide this link; administrators can link existing candidate records. Email matching does not grant access.</p>
        <label for="session-cv">Candidate CV (optional)</label>
        <select id="session-cv" v-model="form.cv_id" :disabled="!form.job_id"><option value="">Use the candidate's linked application CV when available</option><option v-for="cv in cvs" :key="cv.id" :value="cv.id">{{ cv.filename }}</option></select>
        <p class="muted">For imported CVs, choose the record you have confirmed belongs to this candidate. Application CVs belonging to another candidate are rejected.</p>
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
      </article>
      <button class="secondary" :disabled="loading" @click="load">Refresh sessions</button>
    </section>
  </div>
</template>
