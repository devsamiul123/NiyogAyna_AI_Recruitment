<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { request } from '../../services/api.js'
const props = defineProps({
  sessions: { type: Array, default: () => [] },
  jobId: { type: String, default: '' },
  role: { type: String, required: true },
  loading: Boolean,
  busy: Boolean,
})
const emit = defineEmits(['deleted', 'busy-change'])
const search = ref('')
const status = ref('scheduled')
const target = ref(null)
const selected = ref([])
const deleting = ref(false)
const error = ref('')
let stopped = false
const scoped = computed(() => props.sessions.filter((row) => !props.jobId || row.job_id === props.jobId))
const filteredSessions = computed(() =>
  scoped.value
    .filter(
      (row) =>
        (status.value === 'scheduled'
          ? ['scheduled', 'in_progress'].includes(row.status)
          : row.status === 'completed') &&
        row.candidate_name.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase()),
    )
    .sort((a, b) => (Date.parse(b.created_at) || 0) - (Date.parse(a.created_at) || 0)),
)
const canSelect = computed(() => props.role === 'interviewer' && Boolean(props.jobId))
const allSelected = computed(() => filteredSessions.value.length > 0 && filteredSessions.value.every(row => selected.value.includes(row.id)))
function selectAll() {
  selected.value = allSelected.value ? [] : filteredSessions.value.map(row => row.id)
}
function confirmSelected() {
  target.value = filteredSessions.value.filter(row => selected.value.includes(row.id))
  error.value = ''
}
watch(filteredSessions, rows => {
  selected.value = selected.value.filter(id => rows.some(row => row.id === id))
})
watch([status, search], () => { selected.value = []; target.value = null })
watch(
  () => props.jobId,
  () => {
    search.value = ''
    status.value = 'scheduled'
    target.value = null
    selected.value = []
    error.value = ''
  },
)
watch(deleting, (value) => emit('busy-change', value))
async function remove() {
  if (deleting.value || props.busy || !target.value?.length) return
  const records = [...target.value], jobId = props.jobId
  deleting.value = true
  error.value = ''
  try {
    if (records.length === 1) await request('/interview-sessions/' + records[0].id, { method: 'DELETE' })
    else await request('/interview-sessions/bulk', { method: 'DELETE', body: JSON.stringify({ job_id: jobId, session_ids: records.map(row => row.id) }) })
    if (!stopped) {
      target.value = null
      selected.value = selected.value.filter(id => !records.some(row => row.id === id))
      emit('deleted')
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) deleting.value = false
  }
}
onUnmounted(() => {
  stopped = true
})
</script>
<template>
  <section class="panel interview-sessions-panel">
    <div class="compact-heading">
      <h2>
        Your sessions <span class="count">{{ filteredSessions.length }}</span>
      </h2>
      <div>
        <label for="sessions-status">Status</label>
        <select id="sessions-status" v-model="status">
          <option value="scheduled">Scheduled</option>
          <option value="completed">Completed</option>
        </select>
      </div>
      <div>
        <label for="sessions-candidate-search">Find candidate</label>
        <input
          id="sessions-candidate-search"
          v-model="search"
          type="search"
          placeholder="Search candidate name"
        />
      </div>
    </div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <div
      v-if="target"
      class="notice session-delete-confirm"
      role="alertdialog"
      aria-labelledby="delete-session-title"
    >
      <h3 id="delete-session-title">{{ target.length === 1 ? 'Delete interview with ' + target[0].candidate_name + '?' : 'Delete ' + target.length + ' selected sessions?' }}</h3>
      <p v-if="target.length === 1">{{ target[0].job_title }} - {{ new Date(target[0].scheduled_at).toLocaleString() }}</p>
      <details v-else><summary>Review selected sessions</summary><ul><li v-for="row in target" :key="row.id">{{ row.candidate_name }} · {{ new Date(row.scheduled_at).toLocaleString() }}</li></ul></details>
      <p>
        This permanently deletes the selected sessions' audio, transcripts, reviews, analyses, assessments and linked invitations. Active calls will disconnect.
      </p>
      <div class="actions">
        <button class="danger" :disabled="deleting || busy" @click="remove">
          {{ deleting ? 'Deleting...' : target.length === 1 ? 'Delete session and data' : 'Delete selected sessions and data' }}
        </button>
        <button class="secondary" :disabled="deleting" @click="target = null">Cancel</button>
      </div>
    </div>
    <div v-if="canSelect" class="actions session-bulk-actions">
      <button type="button" class="secondary" :disabled="deleting || busy || loading || !filteredSessions.length" @click="selectAll">{{ allSelected ? 'Clear selection' : 'Select all in this view' }}</button>
      <span class="muted">{{ selected.length }} selected</span>
      <button type="button" class="danger" :disabled="deleting || busy || !selected.length" @click="confirmSelected">Delete selected ({{ selected.length }})</button>
    </div>
    <p v-if="!loading && !filteredSessions.length" class="muted">
      No sessions match this job and candidate search.
    </p>
    <div class="compact-table-wrap interview-sessions-scroll">
      <table v-if="filteredSessions.length" class="compact-table">
        <thead>
          <tr>
            <th v-if="canSelect" scope="col"><input type="checkbox" :checked="allSelected" :disabled="deleting || busy || loading" aria-label="Select all sessions in this view" @change="selectAll" /></th>
            <th>Candidate</th>
            <th>Job</th>
            <th>Scheduled</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in filteredSessions" :key="item.id">
            <td v-if="canSelect"><input v-model="selected" type="checkbox" :value="item.id" :disabled="deleting || busy || loading" :aria-label="'Select session for ' + item.candidate_name" /></td>
            <td>
              {{ item.candidate_name
              }}<small v-if="!item.candidate_account_linked">Account link needed</small>
            </td>
            <td>{{ item.job_title }}</td>
            <td>{{ new Date(item.scheduled_at).toLocaleString() }}</td>
            <td>
              <span class="pill"
                >{{ item.synthetic ? 'Dummy - ' : '' }}{{ item.status.replace('_', ' ') }}</span
              >
            </td>
            <td>
              <div class="actions">
                <RouterLink
                  :to="(role === 'candidate' ? '/candidate/interviews/' : '/interviews/') + item.id"
                  >{{ item.status === 'completed' ? 'Open saved room' : 'Join room' }}</RouterLink
                ><RouterLink
                  v-if="role === 'interviewer' && item.status === 'completed'"
                  :to="'/interview-analysis/' + item.id"
                  >Analyze interview</RouterLink
                >
                <button
                  v-if="role === 'interviewer'"
                  class="text-button text-error"
                  :disabled="deleting || busy"
                  :aria-label="'Delete interview session for ' + item.candidate_name"
                  @click="target = [item]; error = ''"
                >
                  Delete
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>

<style scoped>
.session-bulk-actions { margin: 12px 0; }
.compact-table input[type='checkbox'] { width: auto; }
.session-delete-confirm ul { max-height: 30vh; overflow: auto; padding-left: 20px; }
</style>
