<script setup>
import './collection/cvs.css'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAISelection } from '../../shared/ai/useAISelection.js'
import { useCVWorkspace } from './useCVWorkspace.js'
import './screening/screening.css'
import { useScreening } from './screening/useScreening.js'
import WorkflowProgress from '../../shared/components/WorkflowProgress.vue'
import { useCVWorkflow } from './useCVWorkflow.js'
import DriveImport from './collection/DriveImport.vue'
import ProcessingQueue from './collection/ProcessingQueue.vue'
import CVOverview from './collection/CVOverview.vue'
import DetailsDrawer from '../../shared/components/DetailsDrawer.vue'
import ScoreRing from '../../shared/components/ScoreRing.vue'
import { request } from '../../shared/services/api.js'
import { fileSize, statusLabel } from './collection/status.js'
const route = useRoute()
const router = useRouter()
const cv = useCVWorkspace()
const semantic = useScreening()
const workflow = useCVWorkflow()
const { active: activeWorkflow, busy: workflowBusy, error: workflowError } = workflow
const stageLabels = { text: 'Extract text', analysis: 'Analyze with AI', semantic: 'Semantic matching', scoring: 'Scoring & ranking' }
const processingSteps = computed(() => Object.entries(stageLabels).map(([id, label], index) => {
  const run = activeWorkflow.value, saved = run?.steps?.[id]
  const totals = [workspace.value?.stats.total || 0, flow.value.text || 0, flow.value.text || 0, flow.value.matched || 0]
  const done = { text: flow.value.text, analysis: flow.value.analysis, semantic: flow.value.semantic, scoring: flow.value.scored }
  return { id, label, total: run ? saved?.total ?? (index ? run.steps?.[Object.keys(stageLabels)[index - 1]]?.passed || 0 : run.total) : totals[index],
    done: run ? saved?.completed || 0 : done[id] || 0,
    passed: run ? saved?.passed || 0 : id === 'semantic' ? flow.value.matched || 0 : done[id] || 0,
    failed: run ? saved?.failed || 0 : ({ text: workspace.value?.stats.text_failed, analysis: workspace.value?.stats.analysis_failed, semantic: semanticData.value?.semantic_failed }[id] || 0),
    running: run?.stage === id }
}))
const canStartWorkflow = computed(() => !activeWorkflow.value && !workflowBusy.value && !active.value.length && !semanticQueue.value.length && !(workspace.value?.scoring_batches || []).length &&
  (flow.value.matched || 0) <= (flow.value.scored || 0) + (semanticData.value?.scorable_ids?.length || 0) && ai.ready.value && semanticData.value?.job.approved &&
  ((workspace.value?.stats.waiting_text || 0) + (workspace.value?.stats.text_failed || 0) + (workspace.value?.stats.waiting_analysis || 0) +
   (workspace.value?.stats.analysis_failed || 0) + (semanticData.value?.waiting_semantic || 0) + (semanticData.value?.semantic_failed || 0) +
   (semanticData.value?.scorable_ids?.length || 0)) > 0)
watch(workflow.runs, () => { if (route.params.jobId) { cv.refresh(); semantic.refresh() } })
const scoreDetail = ref(null), scoreError = ref('')
let overviewVersion = 0
const flow = computed(() => semanticData.value?.workflow || {})
function closeOverview() { overviewVersion++; cv.closeDetail(); scoreDetail.value = null; scoreError.value = '' }
const {
  data: semanticData,
  busy: semanticBusy,
  error: semanticError,
  notice: semanticNotice,
  connectionError: semanticConnection,
  matchDetail
} = semantic
const semanticStates = computed(
  () => new Map((semanticData.value?.file_states || []).map((item) => [item.cv_id, item]))
)
const semanticQueue = computed(() => (semanticData.value?.active_searches || []).map((batch, index) => ({
  ...batch, operation: 'semantic', sequence: index + 1,
})))
const semanticLabel = (item) =>
  item?.stale
    ? 'Refresh needed'
    : { matching: 'Match', close: 'Close match', unmatched: 'Unmatched' }[item?.label] ||
      { queued: 'Semantic queued', running: 'Matching CV', failed: 'Semantic needs attention' }[item?.status] ||
      'Not matched yet'
async function viewFile(file) {
  const identifier = typeof file === 'string' ? file : file.id
  const version = ++overviewVersion, jobId = route.params.jobId
  scoreDetail.value = null; scoreError.value = ''
  await Promise.all([cv.showDetail(identifier), semantic.showMatch(identifier), (async () => {
    try {
      const result = await request(`/cv-workspace/screening/jobs/${jobId}/files/${identifier}/score`)
      if (!stopped && version === overviewVersion && jobId === route.params.jobId) scoreDetail.value = result
    } catch (exception) { if (!stopped && version === overviewVersion) scoreError.value = exception.message }
  })()])
}
const {
  jobs,
  workspace,
  history,
  worker,
  loading,
  busy,
  error,
  connectionError,
  notice,
  uploadResults,
  detail,
  detailLoading
} = cv
const files = ref([])
const fileInput = ref(null)
const dragging = ref(false)
const ai = useAISelection()
const search = ref('')
const filter = ref('')
const offset = ref(0)
const active = computed(() => workspace.value?.active_batches || [])
const stored = computed(() => workspace.value?.stats.waiting_text || 0)
const queue = computed(() => [...active.value.map(row => ({ ...row, operation: row.operation === 'analysis' ? 'AI analysis' : 'Text extraction' })), ...semanticQueue.value.map(row => ({ ...row, operation: 'Semantic matching' })), ...(workspace.value?.scoring_batches || []).map(row => ({ ...row, operation: 'Scoring' }))].sort((a, b) => new Date(a.created_at) - new Date(b.created_at)))
async function cancelQueued(batch) {
  if (batch.operation === 'Scoring') await semantic.cancelBatch(batch.id)
  else if (batch.operation === 'Semantic matching') await semantic.cancelSearch(batch.id)
  else await cv.cancelBatch(batch.id)
}
let searchTimer
let stopped = false

function chooseFiles(values) {
  if (busy.value) return
  const selected = [...values]
  if (selected.length > 50) {
    error.value = 'Choose up to 50 CVs per upload.'
    return
  }
  if (selected.reduce((total, file) => total + file.size, 0) > 100 * 1024 * 1024) {
    error.value = 'The combined upload must be 100 MB or less.'
    return
  }
  files.value = selected
  error.value = ''
}
function drop(event) {
  dragging.value = false
  chooseFiles(event.dataTransfer.files)
}
async function upload() {
  if (!files.value.length) return
  if (await cv.upload(files.value)) {
    files.value = []
    if (fileInput.value) fileInput.value.value = ''
  }
}
async function selectJob() {
  if (!route.params.jobId && jobs.value.length) {
    await router.replace({ path: '/cv-workspace/' + jobs.value[0].id, query: route.query })
    return
  }
  closeOverview()
  clearTimeout(searchTimer)
  files.value = []
  if (fileInput.value) fileInput.value.value = ''
  offset.value = 0
  search.value = filter.value = ''
  await Promise.all([cv.selectJob(route.params.jobId), semantic.load(route.params.jobId), workflow.load(route.params.jobId)])
}
function filterFiles() {
  offset.value = 0
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => cv.filterFiles({ offset: 0, search: search.value, status: filter.value }), 250)
}
async function filePage(change) {
  offset.value += change * 25
  await cv.filterFiles({ offset: offset.value })
}
function openJob(event) {
  if (event.target.value) router.push('/cv-workspace/' + event.target.value)
}
watch(() => route.params.jobId, selectJob)
onMounted(async () => {
  await cv.load()
  if (stopped) return

  await selectJob()
})
onUnmounted(() => {
  stopped = true
  clearTimeout(searchTimer)
  cv.stop()
  semantic.stop()
  workflow.stop()
  overviewVersion++
})
</script>
<template>
  <div class="cv-workspace">
    <header class="page-header cv-page-header">
      <div>
        <p class="eyebrow">PRE-INTERVIEW / APPLIED JOBS</p>
        <h1>{{ workspace?.job.title || (route.params.jobId ? 'Job collection' : 'Applied Jobs') }}</h1>
        <p class="muted">Collect CVs by job. Extract when you're ready.</p>
      </div>
      <div v-if="jobs.length && route.params.jobId" class="cv-job-select">
        <label for="cv-job">Job collection</label>
        <select id="cv-job" :value="route.params.jobId" @change="openJob">
          <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select>
        <RouterLink :to="'/jobs/' + route.params.jobId" class="cv-caption">View job description</RouterLink>
        <RouterLink :to="'/jobs/' + route.params.jobId + '/feasibility'" class="cv-caption">Requirement feasibility</RouterLink>
        <RouterLink :to="{ path: '/interviews', query: { job: route.params.jobId } }" class="cv-caption">Schedule interviews</RouterLink>
        <RouterLink :to="'/cv-workspace/' + route.params.jobId + '/synthetic-applications'" class="button secondary">Generate dummy applications</RouterLink>
      </div>
    </header>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="connectionError" class="notice error" role="alert">
      Connection interrupted: {{ connectionError }}. Reconnecting automatically.
      <button class="secondary" @click="cv.refresh()">Refresh</button>
    </p>
    <p v-if="notice" class="notice cv-success" role="status">{{ notice }}</p>
    <p v-if="loading" class="notice" role="status">Loading applied jobs</p>
    <section v-if="!loading && !jobs.length && !error" class="panel cv-empty">
      <h2>Start with a job description</h2>
      <p>Create a job, then collect its candidate and interviewer CVs here.</p>
      <RouterLink to="/jobs/new" class="button">Create job description</RouterLink>
    </section>
    <template v-if="workspace">
      <section class="panel cv-processing-hub">
        <div class="cv-workflow-heading"><div><h2>CV processing</h2><p class="cv-caption">{{ workspace.stats.total }} CVs / {{ flow.matched || 0 }} eligible / {{ flow.scored || 0 }} scored</p></div>
          <button v-if="!activeWorkflow" :disabled="!canStartWorkflow" @click="workflow.start(ai.selection())">{{ workflowBusy ? 'Starting...' : 'Start processing' }}</button>
          <button v-else class="secondary" :disabled="workflowBusy" @click="workflow.cancel()">Cancel run</button>
        </div>
        <p v-if="workflowError || semanticError || semanticConnection" class="notice error" role="alert">{{ workflowError || semanticError || semanticConnection }}</p>
        <p v-if="semanticData && !semanticData.job.approved" class="notice">Approve the latest job description and score weights to process CVs.</p>
        <WorkflowProgress embedded label="CV processing steps" :steps="processingSteps" />
      </section>
      <details class="panel"><summary>Collect CVs</summary>
      <div class="cv-collection-sources">
        <section class="panel cv-upload-panel">
          <div class="cv-section-heading">
            <span class="cv-section-number">01</span>
            <div>
              <h2>Collect CVs</h2>
              <p class="cv-caption">Candidate applications arrive here automatically.</p>
            </div>
          </div>
          <div
            class="cv-dropzone"
            :class="{ dragging, 'cv-drop-disabled': busy }"
            @dragover.prevent="dragging = !busy"
            @dragleave.prevent="dragging = false"
            @drop.prevent="drop"
          >
            <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5">
              <path d="M12 16V3m-4 4 4-4 4 4M4 15v5h16v-5" />
            </svg>
            <label for="cv-upload">{{
              files.length ? files.length + ' files selected' : 'Drop CVs here or choose files'
            }}</label>
            <p class="cv-caption">PDF or DOCX Â· 10 MB each Â· 50 files / 100 MB per upload</p>
            <input
              id="cv-upload"
              ref="fileInput"
              type="file"
              accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
              multiple
              :disabled="busy"
              @change="chooseFiles($event.target.files || [])"
            />
          </div>
          <div class="cv-upload-footer">
            <span class="cv-caption">
              {{
                files.length
                  ? fileSize(files.reduce((total, file) => total + file.size, 0)) + ' selected'
                  : 'Private to you and this job'
              }}
            </span>
            <button :disabled="busy || !files.length" @click="upload">{{ busy ? 'Please waitâ€¦' : 'Upload CVs' }}</button>
          </div>
          <details v-if="files.length" class="cv-selected-files">
            <summary>Selected files</summary>
            <ul>
              <li v-for="(file, index) in files" :key="index">
                {{ file.name }}
                <span>{{ fileSize(file.size) }}</span>
              </li>
            </ul>
          </details>
          <details v-if="uploadResults" class="cv-upload-results" open>
            <summary>
              {{ uploadResults.stored }} stored Â· {{ uploadResults.duplicates }} duplicates Â·
              {{ uploadResults.rejected }} rejected
            </summary>
            <ul>
              <li v-for="(result, index) in uploadResults.results" :key="index">
                <strong>{{ result.filename }}</strong>
                <span :class="{ 'cv-text-error': result.status === 'rejected' }">
                  {{ result.message || 'Stored Â· waiting to extract' }}
                </span>
              </li>
            </ul>
          </details>
        </section>
        <DriveImport :key="workspace.job.id" :job-id="workspace.job.id" @imported="cv.refresh()" />
      </div>

      </details>
      <div class="cv-content-grid">
        <section class="panel cv-files-panel">
          <div class="compact-heading"><h2>Candidates <span class="count">{{ workspace.stats.total }}</span></h2><small class="muted">Current scores first</small></div>
          <div class="cv-file-filters"><input id="cv-file-search" v-model="search" type="search" aria-label="Search CV filenames" placeholder="Search CV filenames" @input="filterFiles" /><select v-model="filter" aria-label="CV status" @change="filterFiles"><option value="">All statuses</option><option v-for="status in ['stored', 'text_ready', 'queued', 'running', 'ready', 'failed']" :key="status" :value="status">{{ statusLabel(status) }}</option></select></div>
          <div class="table-scroll"><table class="data-table cv-file-table"><thead><tr><th>Candidate / CV</th><th>Progress</th><th>Score</th><th></th></tr></thead><tbody>
            <tr v-for="file in workspace.files" :key="file.id"><td><strong>{{ file.screening?.name || file.filename }}</strong><small>{{ file.screening?.email || file.filename }} / {{ file.source === 'synthetic' ? 'Dummy' : file.source.replaceAll('_', ' ') }}</small></td>
              <td><span class="cv-badge">{{ file.screening?.stale ? 'Refresh needed' : file.screening ? 'Scored' : semanticLabel(semanticStates.get(file.id)) === 'Not matched yet' ? statusLabel(file.status) : semanticLabel(semanticStates.get(file.id)) }}</span><details v-if="file.error_message"><summary>Issue</summary><p>{{ file.error_message }}</p></details></td>
              <td class="cv-score-cell"><template v-if="file.screening && !file.screening.stale"><ScoreRing :score="file.screening.score" /><small>Rank {{ file.screening.rank }}</small></template><span v-else class="muted">-</span></td>
              <td><button class="secondary" :aria-label="'View data for ' + file.filename" @click="viewFile(file)">View</button></td></tr>
          </tbody></table><p v-if="!workspace.files.length" class="muted">No CVs in this view.</p></div>
          <div v-if="workspace.file_count > 25" class="cv-pagination"><button class="secondary" :disabled="offset === 0" @click="filePage(-1)">Previous</button><small>{{ offset + 1 }}-{{ Math.min(offset + 25, workspace.file_count) }} of {{ workspace.file_count }}</small><button class="secondary" :disabled="offset + 25 >= workspace.file_count" @click="filePage(1)">Next</button></div>
        </section>
        <ProcessingQueue :batches="queue" :runs="workflow.runs.value" :legacy="history.batches" :busy="busy || semanticBusy || workflowBusy" @cancel="cancelQueued" />
      </div>
      <DetailsDrawer :open="Boolean(detail || detailLoading)" title="CV overview" @close="closeOverview">
        <p v-if="detailLoading" role="status">Loading CV overview...</p>
        <p v-if="scoreError" class="notice error">{{ scoreError }}</p>
        <CVOverview v-if="detail" :cv="detail" :match="matchDetail" :score="scoreDetail" :job-id="String(workspace.job.id)" />
      </DetailsDrawer>
    </template>
  </div>
</template>
