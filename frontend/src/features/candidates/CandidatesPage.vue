<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { listRecords, request } from '../../shared/services/api.js'
const jobs = ref([]),
  jobId = ref(''),
  candidates = ref([]),
  total = ref(0),
  offset = ref(0)
const loading = ref(false),
  error = ref('')
const pendingDeletion = ref(null), deleting = ref(false)
let version = 0,
  stopped = false
async function load() {
  const current = ++version
  loading.value = true
  error.value = ''
  try {
    const data = await request(
      '/candidates/directory?limit=50&offset=' + offset.value + (jobId.value ? '&job_id=' + jobId.value : '')
    )
    if (!stopped && current === version) {
      candidates.value = data.candidates
      total.value = data.total
    }
  } catch (exception) {
    if (!stopped && current === version) error.value = exception.message
  } finally {
    if (current === version) loading.value = false
  }
}
function filter() {
  pendingDeletion.value = null
  offset.value = 0
  load()
}
function page(direction) {
  pendingDeletion.value = null
  offset.value += direction * 50
  load()
}
async function removeCandidate() {
  if (deleting.value || !pendingDeletion.value?.candidate_ids?.length) return
  deleting.value = true
  try {
    await request('/candidates', { method: 'DELETE', body: JSON.stringify({ candidate_ids: pendingDeletion.value.candidate_ids }) })
    if (!stopped) { pendingDeletion.value = null; offset.value = 0; await load() }
  } catch (exception) { if (!stopped) error.value = exception.message }
  finally { deleting.value = false }
}
onMounted(async () => {
  try {
    jobs.value = await listRecords('jobs')
    await load()
  } catch (exception) {
    error.value = exception.message
  }
})
onUnmounted(() => {
  stopped = true
  version++
})
</script>
<template>
  <header class="page-header">
    <h1>Candidates</h1>
    <p class="muted">Applications, eligibility and interview participation in one place.</p>
  </header>
  <section class="panel candidates-list-panel">
    <div class="compact-heading">
      <h2>
        All candidates <span class="count">{{ total }}</span>
      </h2>
      <div>
        <label for="candidate-job">Filter by job</label
        ><select id="candidate-job" v-model="jobId" :disabled="deleting" @change="filter">
          <option value="">All jobs</option>
          <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select>
      </div>
      <button class="secondary" :disabled="loading" @click="load">Refresh</button>
    </div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <section v-if="pendingDeletion" class="notice" role="alertdialog" aria-label="Delete candidate records">
      <strong>Delete {{ pendingDeletion.full_name }} from {{ jobId ? 'this job' : 'your jobs' }}?</strong>
      <p>Linked CVs, interviews, transcripts, scores and reports will be deleted. The login account and other interviewers' records are kept. This cannot be undone.</p>
      <div class="actions"><button class="danger" :disabled="deleting" @click="removeCandidate">{{ deleting ? 'Deleting...' : 'Delete candidate records' }}</button><button class="secondary" :disabled="deleting" @click="pendingDeletion = null">Cancel</button></div>
    </section>
    <p v-if="loading" role="status">Loading candidates...</p>
    <div class="compact-table-wrap candidates-list-scroll">
      <table class="compact-table">
        <thead>
          <tr>
            <th>Candidate</th>
            <th>Applications</th>
            <th>Eligible jobs</th>
            <th>Appointed</th>
            <th>Participated</th>
            <th v-if="jobId">CV score</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="candidate in candidates" :key="candidate.id">
            <td>
              <strong>{{ candidate.full_name }}</strong
              ><small>{{ candidate.email }}</small>
            </td>
            <td>{{ candidate.applications }}</td>
            <td>{{ candidate.eligible_jobs }}</td>
            <td>{{ candidate.appointed }}</td>
            <td>{{ candidate.participated }}</td>
            <td v-if="jobId">
              <span class="pill">{{ candidate.score == null ? 'Not scored' : candidate.score + ' / 100' }}</span>
            </td>
            <td><button class="secondary" :disabled="deleting || !candidate.candidate_ids?.length" @click="pendingDeletion = candidate">Delete data</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-if="!loading && !candidates.length" class="muted">
      No candidates for this selection. Candidates appear when they apply or use Dummy Job Apply.
    </p>
    <div class="actions">
      <button class="secondary" :disabled="loading || deleting || offset === 0" @click="page(-1)">Previous</button
      ><span class="muted">{{ total ? offset + 1 : 0 }}–{{ Math.min(offset + 50, total) }} of {{ total }}</span
      ><button class="secondary" :disabled="loading || deleting || offset + 50 >= total" @click="page(1)">Next</button>
    </div>
  </section>
</template>
<style scoped>
.candidates-list-panel {
  display: flex;
  flex-direction: column;
  height: 560px;
  overflow: hidden;
}
.candidates-list-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.candidates-list-scroll th {
  position: sticky;
  top: 0;
  z-index: 1;
}
</style>
