<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useAISelection } from '../../../shared/ai/useAISelection.js'
import { request } from '../../../shared/services/api.js'

const props = defineProps({ jobId: { type: String, required: true }, revision: { type: String, default: '' } })
const emit = defineEmits(['updated'])
const ai = useAISelection()
const sessions = ref([]), selected = ref([]), batches = ref([])
const settings = ref({ questions: 6, language: 'english', follow_ups: true })
const loading = ref(false), busy = ref(false), error = ref(''), search = ref('')
let version = 0, stopped = false, timer
const active = computed(() => batches.value.filter(batch => ['queued', 'running'].includes(batch.status)))
const reserved = computed(() => new Set(active.value.flatMap(batch => batch.items
  .filter(item => ['queued', 'running'].includes(item.status)).map(item => item.interview_id))))
const visible = computed(() => sessions.value.filter(session =>
  `${session.candidate_name} ${session.filename}`.toLowerCase().includes(search.value.toLowerCase())))
const valid = computed(() => ai.ready.value && selected.value.length > 0 && selected.value.length <= 50 &&
  Number.isInteger(settings.value.questions) &&
  settings.value.questions >= 2 && settings.value.questions <= 12)

function date(value) { return new Date(value).toLocaleString() }
async function refresh() {
  const current = ++version, jobId = props.jobId
  loading.value = true
  error.value = ''
  clearTimeout(timer)
  try {
    const [rows, history] = await Promise.all([
      request(`/interviews/synthetic/jobs/${jobId}/sessions`), request(`/interviews/synthetic/jobs/${jobId}/transcripts`),
    ])
    if (stopped || current !== version || jobId !== props.jobId) return
    const finished = new Set(batches.value.flatMap(batch => batch.items.filter(item => item.status === 'succeeded').map(item => item.id)))
    const updated = history.some(batch => batch.items.some(item => item.status === 'succeeded' && !finished.has(item.id)))
    sessions.value = rows
    batches.value = history
    selected.value = selected.value.filter(id => rows.some(row => row.interview_id === id) && !reserved.value.has(id))
    if (updated) emit('updated')
  } catch (exception) {
    if (!stopped && current === version) error.value = exception.message
  } finally {
    if (!stopped && current === version) {
      loading.value = false
      if (active.value.length) timer = setTimeout(refresh, 4000)
    }
  }
}
async function generate() {
  if (busy.value || loading.value || !valid.value) return
  const jobId = props.jobId
  busy.value = true
  error.value = ''
  try {
    await request(`/interviews/synthetic/jobs/${jobId}/transcripts`, {
      method: 'POST', body: JSON.stringify({ ...settings.value, ...ai.selection(), interview_ids: [...selected.value] }),
    })
    if (!stopped && jobId === props.jobId) {
      selected.value = []
      await refresh()
    }
  } catch (exception) {
    if (!stopped && jobId === props.jobId) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
async function cancel(batchId) {
  if (busy.value) return
  const jobId = props.jobId
  busy.value = true
  try {
    await request(`/interviews/synthetic/jobs/${jobId}/transcripts/${batchId}/cancel`, { method: 'POST' })
    if (!stopped && jobId === props.jobId) await refresh()
  } catch (exception) {
    if (!stopped && jobId === props.jobId) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
watch(() => [props.jobId, props.revision], ([id], previous) => {
  if (id !== previous?.[0]) {
    selected.value = []
    sessions.value = []
    batches.value = []
    search.value = ''
  }
  refresh()
}, { immediate: true })
onUnmounted(() => { stopped = true; version++; clearTimeout(timer) })
</script>

<template>
  <details id="synthetic-interviews" class="panel synthetic-transcripts">
    <summary>Generate synthetic interview transcripts <span class="pill">Testing</span></summary>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <div class="generator-settings">
      <label>Questions<input id="dummy-questions" v-model.number="settings.questions" type="number" min="2" max="12" :disabled="busy" /></label>
      <label>Language<select v-model="settings.language" :disabled="busy"><option value="english">English</option><option value="bangla">Bangla</option><option value="mixed">English &amp; Bangla</option></select></label>
    </div>
    <div class="compact-heading generator-toolbar">
      <label class="compact-check"><input v-model="settings.follow_ups" type="checkbox" :disabled="busy" /> Include follow-up questions</label>
      <button class="text-button" :disabled="busy || loading" @click="refresh">Refresh generator</button>
    </div>
    <div class="compact-heading generator-toolbar">
      <label>Find a scheduled candidate<input v-model="search" type="search" placeholder="Name or CV filename" /></label>
      <span>{{ selected.length }} sessions selected</span>
      <button type="button" class="text-button" :disabled="busy || loading" @click="selected = visible.filter(row => !reserved.has(row.interview_id)).slice(0, 50).map(row => row.interview_id)">Select eligible sessions</button>
      <button type="button" class="text-button" :disabled="busy" @click="selected = []">Clear</button>
    </div>
    <div v-if="visible.length" class="generator-candidates compact-table-wrap">
      <table class="compact-table">
        <thead><tr><th scope="col" aria-label="Select session"></th><th scope="col">Candidate</th><th scope="col">Date</th></tr></thead>
        <tbody>
          <tr v-for="session in visible" :key="session.interview_id">
            <td><input v-model="selected" type="checkbox" :value="session.interview_id" :disabled="busy || loading || reserved.has(session.interview_id) || (selected.length >= 50 && !selected.includes(session.interview_id))" :aria-label="'Select session ' + session.interview_id" /></td>
            <td>{{ session.candidate_name }}</td>
            <td>{{ date(session.scheduled_at) }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="muted">{{ loading ? 'Loading scheduled sessions…' : 'No eligible sessions. Schedule an interview for a current scored matching or close CV first. Existing transcripts and sessions with participant activity are excluded.' }}</p>
    <div class="actions">
      <button :disabled="busy || loading || !valid" @click="generate">{{ busy ? 'Queueing…' : 'Generate transcript' }}</button>
    </div>
    <details v-if="batches.length" :open="batches.some(row => ['queued', 'running'].includes(row.status))" class="generation-history">
      <summary>Generation queue &amp; results</summary>
      <article v-for="batch in batches" :key="batch.id" class="generation-batch">
        <div class="compact-heading">
          <strong>{{ batch.status }} / {{ batch.counts.succeeded }} of {{ batch.total }} saved</strong>
          <small>{{ batch.provider }} / {{ batch.model }}</small>
          <button v-if="['queued', 'running'].includes(batch.status)" class="secondary" :disabled="busy" @click="cancel(batch.id)">Cancel batch</button>
        </div>
        <progress :value="batch.total - batch.counts.queued - batch.counts.running" :max="Math.max(1, batch.total)" aria-label="Synthetic generation progress"></progress>
        <p class="muted">{{ batch.counts.queued }} queued / {{ batch.counts.running }} generating / {{ batch.counts.failed }} need attention</p>
        <details>
          <summary>View conversations &amp; errors</summary>
          <div v-for="item in batch.items" :key="item.id" class="generation-result">
            <div><strong>{{ item.filename || 'CV removed' }} / session {{ item.interview_id?.slice(0, 8) || 'removed' }}</strong><small>{{ Object.values(item.scenario).join(' / ') }} / {{ item.stage }} / attempt {{ item.attempts }}</small><p v-if="item.error_message" class="text-error">{{ item.error_message }}</p></div>
            <RouterLink v-if="item.status === 'succeeded' && item.interview_id" :to="'/analysis-reports/' + item.interview_id">Open analysis</RouterLink>
            <RouterLink v-else-if="item.interview_id" :to="'/interviews/' + item.interview_id">View session</RouterLink>
            <small v-else>Session was deleted</small>
          </div>
        </details>
      </article>
    </details>
  </details>
</template>

<style scoped>
.synthetic-transcripts { margin-bottom: 18px; }
.synthetic-transcripts > summary { cursor: pointer; font-weight: 600; }
.synthetic-transcripts p { font-size: 12px; }
.generator-settings { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 12px 0; }
.generator-toolbar { margin: 10px 0; flex-wrap: wrap; }
.generator-toolbar label { margin: 0; }
.generator-settings input[type='checkbox'] { width: auto; }
.generator-candidates { max-height: 45vh; overflow: auto; margin: 12px 0; }
.generator-candidates small, .generation-result small { display: block; color: #64748b; }
.generation-history { margin-top: 16px; max-height: 65vh; overflow: auto; }
.generation-batch { padding: 12px; margin-top: 10px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; }
.generation-batch progress { width: 100%; }
.generation-result { display: flex; gap: 12px; justify-content: space-between; align-items: center; padding: 8px 0; border-bottom: 1px solid #e2e8f0; }
@media (max-width: 750px) { .generator-settings { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.synthetic-transcripts { padding: 14px; }.generator-settings { max-width: 440px; gap: 10px; margin: 10px 0; }.generator-candidates { max-height: 30vh; margin: 8px 0; }.generator-candidates th, .generator-candidates td { padding: 7px 9px; font-size: 12px; }.generator-toolbar { gap: 10px; }.generation-history { margin-top: 10px; }.generation-batch { padding: 10px; }
</style>
