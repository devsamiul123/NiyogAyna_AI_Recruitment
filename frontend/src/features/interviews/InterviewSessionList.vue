<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { request } from '../../services/api.js'
const props = defineProps({ sessions: { type: Array, default: () => [] }, jobId: { type: String, default: '' }, role: { type: String, required: true }, loading: Boolean, busy: Boolean })
const emit = defineEmits(['deleted', 'busy-change'])
const search = ref('')
const target = ref(null)
const deleting = ref(false)
const error = ref('')
let stopped = false
const scoped = computed(() => props.sessions.filter(row => !props.jobId || row.job_id === props.jobId))
const filteredSessions = computed(() => scoped.value.filter(row => row.candidate_name.toLocaleLowerCase().includes(search.value.trim().toLocaleLowerCase())))
watch(() => props.jobId, () => { search.value = ''; target.value = null; error.value = '' })
watch(deleting, value => emit('busy-change', value))
async function remove() {
  if (deleting.value || props.busy || !target.value) return
  deleting.value = true
  error.value = ''
  try {
    await request('/interview-sessions/' + target.value.id, { method: 'DELETE' })
    if (!stopped) { target.value = null; emit('deleted') }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped) deleting.value = false
  }
}
onUnmounted(() => { stopped = true })
</script>
<template>
  <section class="panel interview-sessions-panel">
    <div class="compact-heading">
      <h2>
        Your sessions <span class="count">{{ filteredSessions.length }}</span>
      </h2>
      <div>
        <label for="sessions-candidate-search">Find candidate</label>
        <input id="sessions-candidate-search" v-model="search" type="search" placeholder="Search candidate name" />
      </div>
    </div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <div v-if="target" class="notice session-delete-confirm" role="alertdialog" aria-labelledby="delete-session-title">
      <h3 id="delete-session-title">Delete interview with {{ target.candidate_name }}?</h3>
      <p>{{ target.job_title }} - {{ new Date(target.scheduled_at).toLocaleString() }}</p>
      <p>This permanently deletes this session's audio, transcript, reviews, analyses and linked invitation emails. An active call will disconnect.</p>
      <div class="actions">
        <button class="danger" :disabled="deleting || busy" @click="remove">{{ deleting ? 'Deleting...' : 'Delete session and data' }}</button>
        <button class="secondary" :disabled="deleting" @click="target = null">Cancel</button>
      </div>
    </div>
    <p v-if="!loading && !filteredSessions.length" class="muted">No sessions match this job and candidate search.</p>
    <div class="compact-table-wrap interview-sessions-scroll">
      <table v-if="filteredSessions.length" class="compact-table">
        <thead>
          <tr>
            <th>Candidate</th>
            <th>Job</th>
            <th>Scheduled</th>
            <th>Status</th>
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in filteredSessions" :key="item.id">
            <td>{{ item.candidate_name }}<small v-if="!item.candidate_account_linked">Account link needed</small></td>
            <td>{{ item.job_title }}</td>
            <td>{{ new Date(item.scheduled_at).toLocaleString() }}</td>
            <td>
              <span class="pill">{{ item.synthetic ? 'Dummy - ' : '' }}{{ item.status.replace('_', ' ') }}</span>
            </td>
            <td>
              <div class="actions">
                <RouterLink :to="(role === 'candidate' ? '/candidate/interviews/' : '/interviews/') + item.id">{{
                  item.status === 'completed' ? 'Open saved room' : 'Join room'
                }}</RouterLink
                ><RouterLink
                  v-if="role === 'interviewer' && item.status === 'completed'"
                  :to="'/interview-analysis/' + item.id"
                  >Analyze interview</RouterLink
                >
                <button v-if="role === 'interviewer'" class="text-button text-error" :disabled="deleting || busy" :aria-label="'Delete interview session for ' + item.candidate_name" @click="target = item; error = ''">Delete</button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
</template>
