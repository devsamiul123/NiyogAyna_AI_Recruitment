<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { request } from '../../../shared/services/api.js'
import WorkflowProgress from '../../../shared/components/WorkflowProgress.vue'

const props = defineProps({ jobId: String, settings: Object, canProcess: Boolean })
const emit = defineEmits(['view', 'updated'])
const data = ref({ entries: [], total: 0, counts: {}, step_counts: {}, interview_total: 0, ready: 0 })
const batches = ref([]), selected = ref([]), filter = ref('not_analyzed'), search = ref(''), offset = ref(0)
const busy = ref(false), loading = ref(false), error = ref('')
const labels = { qa: 'Question and answer analysis', claims: 'CV claim verification', scores: 'Interview scoring', quality: 'Interview quality', assessment: 'Assessment & report' }
const titles = { analyzed: 'Analyzed', not_analyzed: 'Not analyzed', attention: 'Needs attention', processing: 'Processing' }
let version = 0, stopped = false, timer, searchTimer
const steps = computed(() => Object.entries(labels).map(([id, label]) => ({ id, label, done: data.value.step_counts?.[id] || 0,
  total: data.value.interview_total || 0, running: active.value.some(batch => batch.stage === id),
  caption: id === 'qa' ? 'Group questions and check answers' : id === 'claims' ? 'Compare the CV with interview evidence' : id === 'scores' ? 'Assess skills and communication' : id === 'quality' ? 'Review coverage and question quality' : 'Save findings and printable report' })))
const history = computed(() => batches.value.filter(batch => !['queued', 'running'].includes(batch.status)))
const active = computed(() => batches.value.filter(batch => batch.kind === 'interview' && ['queued', 'running'].includes(batch.status)))
const ready = computed(() => data.value.ready || 0)
async function refresh() {
  const current = ++version, jobId = props.jobId
  clearTimeout(timer)
  if (!jobId) return
  loading.value = true
  try {
    const [list, runs] = await Promise.all([
      request(`/analysis-reports/jobs/${jobId}/reviews/interview?status=${filter.value}&search=${encodeURIComponent(search.value)}&offset=${offset.value}`),
      request(`/analysis-reports/jobs/${jobId}/batches`),
    ])
    if (stopped || current !== version || jobId !== props.jobId) return
    data.value = list
    batches.value = runs
    selected.value = selected.value.filter(id => list.entries.some(row => row.id === id && row.selectable))
    error.value = ''
    emit('updated')
  } catch (exception) {
    if (!stopped && current === version) error.value = exception.message
  } finally {
    if (!stopped && current === version) { loading.value = false; timer = setTimeout(refresh, active.value.length ? 2500 : 8000) }
  }
}
async function start() {
  if (busy.value || !props.canProcess || !ready.value) return
  const jobId = props.jobId
  busy.value = true
  error.value = ''
  try {
    await request(`/analysis-reports/jobs/${jobId}/reviews/interview`, { method: 'POST', body: JSON.stringify({ settings: { ...props.settings },
      ...(selected.value.length ? { interview_ids: [...selected.value] } : {}) }) })
    if (!stopped && jobId === props.jobId) { selected.value = []; await refresh() }
  } catch (exception) {
    if (!stopped && jobId === props.jobId) error.value = exception.message
  } finally { if (!stopped) busy.value = false }
}
async function cancel(id) {
  if (busy.value) return
  busy.value = true
  const jobId = props.jobId
  try {
    await request(`/analysis-reports/batches/${id}/cancel`, { method: 'POST' })
    if (!stopped && jobId === props.jobId) await refresh()
  } catch (exception) { if (!stopped && jobId === props.jobId) error.value = exception.message }
  finally { if (!stopped) busy.value = false }
}
function changeFilter() { offset.value = 0; selected.value = []; refresh() }
function find() { clearTimeout(searchTimer); searchTimer = setTimeout(changeFilter, 250) }
function page(direction) { offset.value += direction * 50; refresh() }
watch(() => props.jobId, () => {
  version++; clearTimeout(timer)
  data.value = { entries: [], total: 0, counts: {}, step_counts: {}, interview_total: 0, ready: 0 }
  batches.value = []; selected.value = []; offset.value = 0; error.value = ''; filter.value = 'not_analyzed'; search.value = ''
  refresh()
}, { immediate: true })
onUnmounted(() => { stopped = true; version++; clearTimeout(timer); clearTimeout(searchTimer) })
</script>

<template>
  <template v-if="jobId">
    <div class="analysis-workflow-stats">
      <div><small>Completed interviews</small><strong>{{ data.interview_total || 0 }}</strong></div>
      <div><small>Fully analyzed</small><strong>{{ data.counts.analyzed || 0 }}</strong></div>
      <div><small>Ready to analyze</small><strong>{{ ready }}</strong></div>
      <div><small>Processing</small><strong>{{ data.counts.processing || 0 }}</strong></div>
      <div><small>Needs attention</small><strong>{{ data.counts.attention || 0 }}</strong></div>
    </div>
    <WorkflowProgress :steps="steps" />
    <div class="analysis-content-grid">
      <section class="panel">
        <div class="analysis-run-heading">
          <div><h2>Completed interviews</h2><p class="muted">Each stage finishes for all selected interviews before the next begins.</p></div>
          <button v-if="ready" :disabled="busy || !canProcess" @click="start">{{ busy ? 'Queueing…' : selected.length ? 'Analyze selected (' + selected.length + ')' : 'Analyze ready interviews (' + Math.min(ready, 100) + ')' }}</button>
          <span v-else-if="data.interview_total && !data.counts.processing" class="pill">No new interviews ready</span>
        </div>
        <p v-if="ready > 100 && !selected.length" class="muted">Each run queues the next 100 eligible interviews.</p>
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <div class="analysis-run-filters">
          <input v-model="search" type="search" placeholder="Find a candidate" aria-label="Find an interview candidate" @input="find" />
          <select v-model="filter" aria-label="Interview analysis status" @change="changeFilter"><option value="not_analyzed">Not analyzed</option><option value="all">All interviews</option><option value="analyzed">Analyzed</option><option value="attention">Needs attention</option></select>
          <button class="secondary" :disabled="busy" @click="selected = data.entries.filter(row => row.selectable).map(row => row.id)">Select ready on this page</button>
          <button class="text-button" :disabled="busy" @click="refresh">Refresh</button>
        </div>
        <div v-if="data.entries.length" class="table-scroll">
          <table class="data-table analysis-workflow-table">
            <thead><tr><th>Candidate / round</th><th>Progress</th><th>Status</th><th>Result</th></tr></thead>
            <tbody><tr v-for="row in data.entries" :key="row.id">
              <td><div class="analysis-candidate"><input v-if="row.selectable" v-model="selected" type="checkbox" :value="row.id" :disabled="busy" :aria-label="'Select interview ' + row.name" /><div><strong>{{ row.name }}</strong> <span v-if="row.synthetic" class="pill">Dummy</span><small>{{ new Date(row.scheduled_at).toLocaleString() }} · {{ row.id.slice(0, 8) }}</small></div></div></td>
              <td><div class="analysis-row-steps"><span v-for="(label, key) in labels" :key="key" :class="row.steps?.[key]?.status" :title="label + ': ' + (row.steps?.[key]?.message || 'Not started')">{{ Object.keys(labels).indexOf(key) + 1 }}</span></div><small>{{ row.completed_steps || 0 }}/5 complete</small></td>
              <td>{{ titles[row.status] }}<details v-if="row.status === 'attention'"><summary>Details</summary><p>{{ row.message }}</p><p v-for="(step, key) in row.steps" :key="key">{{ labels[key] }}: {{ step.message }}</p></details></td>
              <td><button class="secondary" @click="emit('view', row.id)">View summary</button></td>
            </tr></tbody>
          </table>
        </div>
        <p v-else class="muted">{{ loading ? 'Loading interviews…' : 'No interviews in this view. New completed sessions appear here automatically.' }}</p>
        <div v-if="data.total > 50" class="actions"><button class="secondary" :disabled="!offset || loading" @click="page(-1)">Previous</button><span>{{ offset + 1 }}–{{ Math.min(offset + 50, data.total) }} of {{ data.total }}</span><button class="secondary" :disabled="offset + 50 >= data.total || loading" @click="page(1)">Next</button></div>
      </section>
      <aside class="analysis-history-column">
        <section v-if="active.length" class="panel">
          <h2>Active analysis runs</h2>
          <article v-for="batch in active" :key="batch.id" class="analysis-batch-row"><div><strong>{{ labels[batch.stage] || 'Preparing' }}</strong><small>{{ batch.counts.succeeded }}/{{ batch.total }} interviews analyzed</small><small>{{ batch.counts.queued }} waiting · {{ batch.counts.running }} processing · {{ batch.counts.failed }} need attention</small><progress :value="batch.counts.succeeded + batch.counts.failed + (batch.counts.cancelled || 0)" :max="Math.max(1, batch.total)" aria-label="Interview analysis batch progress"></progress></div><button class="secondary" :disabled="busy" @click="cancel(batch.id)">Cancel run</button></article>
          <p class="muted">Runs continue after you leave or sign out.</p>
        </section>
        <section class="panel"><h2>Analysis history</h2><p v-if="!history.length" class="muted">No previous runs.</p>
          <details v-if="history.length" class="analysis-run-history">
            <summary>{{ history.length }} recent runs</summary>
            <article v-for="batch in history" :key="batch.id" class="analysis-batch-row"><div><strong>{{ batch.kind === 'interview' ? 'Complete interview analysis' : labels[batch.kind] || batch.kind }} · {{ batch.counts.succeeded }}/{{ batch.total }} saved</strong><small>{{ batch.status }} · {{ new Date(batch.created_at).toLocaleString() }}</small><details v-if="batch.items?.some(item => item.error_message)"><summary>View issues ({{ batch.items.filter(item => item.error_message).length }})</summary><p v-for="item in batch.items.filter(item => item.error_message)" :key="item.interview_id">{{ item.error_message }}</p></details></div></article>
          </details>
        </section>
      </aside>
    </div>
  </template>
  <p v-else class="panel muted">Choose a job to see interview progress, new interviews and saved analysis.</p>
</template>

<style scoped>
.analysis-workflow-stats { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; }
.analysis-workflow-stats > div { padding: 10px 12px; background: #fff; border: 1px solid #dce2eb; border-radius: 10px; }
.analysis-workflow-stats small, .analysis-workflow-table small, .analysis-batch-row small { display: block; color: #64748b; font-size: 11px; }
.analysis-workflow-stats strong { display: block; font-size: 21px; margin-top: 4px; }
.analysis-run-heading, .analysis-batch-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.analysis-run-heading { flex-wrap: wrap; }
.analysis-run-heading .muted { max-width: 660px; margin-bottom: 0; font-size: 11px; }
.analysis-run-heading > button { flex-shrink: 0; }
.analysis-run-filters { display: flex; flex-wrap: wrap; gap: 8px; margin: 12px 0; }
.analysis-run-filters input, .analysis-run-filters select { width: auto; margin: 0; }
.analysis-row-steps { display: flex; gap: 5px; }
.analysis-row-steps span { display: grid; place-items: center; width: 24px; height: 24px; border-radius: 50%; background: #edf2f8; color: #64748b; font-size: 11px; }
.analysis-row-steps .analyzed { background: #dcfce7; color: #166534; }.analysis-row-steps .processing { background: #dbeafe; color: #2456a6; }.analysis-row-steps .attention { background: #fff7ed; color: #9a3412; }
.analysis-batch-row { padding: 12px 0; border-bottom: 1px solid #edf2f8; }.analysis-batch-row > div { flex: 1; }.analysis-batch-row progress { width: 100%; height: 5px; }
.analysis-run-history > summary { cursor: pointer; font-weight: 600; }
.analysis-run-history { max-height: 60vh; overflow: auto; }
.analysis-content-grid { display: grid; grid-template-columns: minmax(0, 1.8fr) minmax(260px, 1fr); gap: 16px; align-items: start; }
.analysis-content-grid > *, .analysis-history-column { min-width: 0; }
.analysis-content-grid .panel { margin: 0; }
.analysis-history-column { display: grid; gap: 14px; }
.analysis-content-grid .table-scroll { max-height: 65vh; overflow: auto; }
.analysis-workflow-table th, .analysis-workflow-table td { padding: 9px; font-size: 12px; }
.analysis-workflow-table td { vertical-align: middle; }
.analysis-candidate { display: flex; align-items: center; gap: 10px; }
.analysis-candidate > div { min-width: 0; }
.analysis-workflow-table input[type="checkbox"] { width: auto; height: auto; min-height: 0; padding: 0; margin: 0; }
.analysis-candidate input[type="checkbox"] { flex: 0 0 auto; }
@media (max-width: 1050px) { .analysis-content-grid { grid-template-columns: 1fr; } }
@media (max-width: 900px) { .analysis-workflow-stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }.analysis-run-heading { align-items: start; flex-direction: column; } }
@media (max-width: 550px) { .analysis-workflow-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
</style>
