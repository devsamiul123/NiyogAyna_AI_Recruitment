<script setup>
import './cvs.css'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useCVWorkspace } from '../../composables/useCVWorkspace.js'
import '../screening/screening.css'
import { useScreening } from '../../composables/useScreening.js'
import ExtractionBatch from './ExtractionBatch.vue'
import { dateLabel, fileSize, stageLabel, statusLabel } from './status.js'
const route = useRoute()
const router = useRouter()
const cv = useCVWorkspace()
const semantic = useScreening()
const {
  data: semanticData,
  busy: semanticBusy,
  error: semanticError,
  notice: semanticNotice,
  connectionError: semanticConnection,
  matchDetail,
} = semantic
const semanticStates = computed(() => new Map((semanticData.value?.file_states || []).map((item) => [item.cv_id, item])))
const semanticQueue = computed(() => semanticData.value?.active_searches || [])
const canSemantic = computed(() => !semanticBusy.value && semanticData.value?.job.approved)
const semanticLabel = (item) =>
  item?.stale
    ? 'Refresh needed'
    : { matching: 'Match', close: 'Close match', unmatched: 'Unmatched' }[item?.label] ||
      { queued: 'Semantic queued', running: 'Matching CV', failed: 'Semantic needs attention' }[item?.status] ||
      'Not matched yet'
async function processSemantic(file = null, retryFailed = false) {
  if (!canSemantic.value) return
  const result = await semantic.search({
    ...(file ? { cv_ids: [file.id] } : {}),
    retry_failed: retryFailed || !!semanticStates.value.get(file?.id)?.retryable,
  })
  if (result) await cv.refresh()
}
async function viewFile(file) {
  await Promise.all([cv.showDetail(file.id), semantic.showMatch(file.id)])
}
const {
  jobs,
  workspace,
  history,
  providers,
  models,
  worker,
  loading,
  busy,
  modelsLoading,
  error,
  connectionError,
  modelError,
  notice,
  uploadResults,
  detail,
  detailLoading,
} = cv
const files = ref([])
const fileInput = ref(null)
const dragging = ref(false)
const provider = ref('ollama')
const model = ref('')
const search = ref('')
const jobSearch = ref('')
const filter = ref('')
const offset = ref(0)
const historyOffset = ref(0)
const categories = [
  'personal_info',
  'skills',
  'education',
  'experience',
  'projects',
  'certifications',
  'extracurricular',
  'others',
]
const timeoutSeconds = ref(120)
const maxAttempts = ref(3)
const settingsValid = computed(
  () =>
    Number.isInteger(timeoutSeconds.value) &&
    timeoutSeconds.value >= 5 &&
    timeoutSeconds.value <= 600 &&
    Number.isInteger(maxAttempts.value) &&
    maxAttempts.value >= 1 &&
    maxAttempts.value <= 5,
)
const emptyProfile = computed(
  () => detail.value?.profile && categories.every((key) => !detail.value.profile[key]) && !detail.value.profile.contact?.length,
)
const filteredJobs = computed(() => jobs.value.filter((job) => job.title.toLowerCase().includes(jobSearch.value.toLowerCase())))
const active = computed(() => workspace.value?.active_batches || [])
const stored = computed(() => workspace.value?.stats.waiting_text || 0)
const selectedProvider = computed(() => providers.value.find((item) => item.id === provider.value))
const analysisWaiting = computed(() => workspace.value?.stats.waiting_analysis || 0)
const canExtract = computed(() => !busy.value && settingsValid.value && stored.value > 0)
const canAnalyze = computed(() => !busy.value && settingsValid.value && !modelsLoading.value && Boolean(model.value))
function process(operation, cvId = null, retryFailed = false) {
  if (!settingsValid.value) return
  const settings = { timeout_seconds: timeoutSeconds.value, max_attempts: maxAttempts.value }
  if (operation === 'analysis') Object.assign(settings, { provider: provider.value, model: model.value })
  return cv.process(operation, settings, cvId, retryFailed)
}
function retryBatch(batch) {
  return process(
    batch.operation,
    batch.items.filter((item) => item.retryable).map((item) => item.cv_id),
    true,
  )
}
function retryFile(file) {
  return process(file.text_status === 'failed' ? 'text' : 'analysis', file.id, true)
}
function cancelFile(file) {
  for (const batch of active.value) {
    const item = batch.items.find((item) => item.cv_id === file.id && ['queued', 'running'].includes(item.status))
    if (item) return cv.cancelBatch(batch.id, item.id)
  }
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
async function chooseProvider(refresh = false) {
  model.value = ''
  await cv.chooseProvider(provider.value, refresh)
  if (!stopped) model.value = models.value[0]?.id || ''
}
async function selectJob() {
  clearTimeout(searchTimer)
  files.value = []
  if (fileInput.value) fileInput.value.value = ''
  offset.value = historyOffset.value = 0
  search.value = filter.value = ''
  await Promise.all([cv.selectJob(route.params.jobId), semantic.load(route.params.jobId)])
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
async function batchPage(change) {
  historyOffset.value += change * 10
  await cv.historyPage(historyOffset.value)
}
function openJob(event) {
  if (event.target.value) router.push('/cv-library/' + event.target.value)
}
watch(() => route.params.jobId, selectJob)
onMounted(async () => {
  await cv.load()
  if (stopped) return
  provider.value =
    providers.value.find((item) => item.configured && item.local)?.id ||
    providers.value.find((item) => item.configured)?.id ||
    'ollama'
  await Promise.all([chooseProvider(), selectJob()])
})
onUnmounted(() => {
  stopped = true
  clearTimeout(searchTimer)
  cv.stop()
  semantic.stop()
})
</script>

<template>
  <div class="cv-workspace">
    <header class="page-header cv-page-header">
      <div>
        <RouterLink v-if="route.params.jobId" to="/cv-library" class="cv-back">← All job collections</RouterLink>
        <p class="eyebrow">PRE-INTERVIEW / CV LIBRARY</p>
        <h1>{{ workspace?.job.title || (route.params.jobId ? 'Job collection' : 'Every CV. One place.') }}</h1>
        <p class="muted">Collect CVs by job. Extract when you’re ready.</p>
      </div>
      <div v-if="route.params.jobId" class="cv-job-select">
        <label for="cv-job">Job collection</label>
        <select id="cv-job" :value="route.params.jobId" @change="openJob">
          <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select>
        <RouterLink :to="'/jobs/' + route.params.jobId" class="cv-caption">View job description ↗</RouterLink>
      </div>
    </header>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="connectionError" class="notice error" role="alert">
      Connection interrupted: {{ connectionError }}. Reconnecting automatically.
      <button class="secondary" @click="cv.refresh()">Refresh</button>
    </p>
    <p v-if="notice" class="notice cv-success" role="status">{{ notice }}</p>
    <p v-if="loading" class="notice" role="status">Loading CV library…</p>
    <template v-if="!route.params.jobId && !loading">
      <div class="cv-collection-tools">
        <label for="cv-job-search">Find a job collection</label>
        <input id="cv-job-search" v-model="jobSearch" type="search" placeholder="Search job titles" />
      </div>
      <div v-if="filteredJobs.length" class="cv-collections">
        <RouterLink v-for="job in filteredJobs" :key="job.id" :to="'/cv-library/' + job.id" class="cv-collection">
          <div class="cv-collection-top">
            <span class="cv-folder" aria-hidden="true">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6">
                <path d="M3 7a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10H3Z" />
              </svg>
            </span>
            <span class="cv-caption">{{
              job.intake_status === 'open' ? 'Applications open' : 'Interviewer uploads available'
            }}</span>
          </div>
          <h2>{{ job.title }}</h2>
          <p class="cv-collection-total">
            <strong>{{ job.stats.total }}</strong>
            CVs collected
          </p>
          <div class="cv-collection-footer">
            <span>{{ job.stats.stored }} waiting · {{ job.stats.ready }} extracted</span>
            <span aria-hidden="true">→</span>
          </div>
          <p v-if="job.stats.running + job.stats.queued" class="cv-collection-active">
            {{ job.stats.running + job.stats.queued }} in extraction queue
          </p>
        </RouterLink>
      </div>
      <section v-else class="panel cv-empty">
        <span class="cv-empty-mark" aria-hidden="true">⌁</span>
        <h2>{{ jobs.length ? 'No matching collections' : 'Start with a job description' }}</h2>
        <p>{{ jobs.length ? 'Try another job title.' : 'Create a job, then collect its candidate and interviewer CVs here.' }}</p>
        <RouterLink v-if="!jobs.length" to="/jobs/new" class="button">Create job description</RouterLink>
      </section>
    </template>
    <template v-if="workspace">
      <div class="cv-stats">
        <div>
          <span>Total CVs</span>
          <strong>{{ workspace.stats.total }}</strong>
        </div>
        <div>
          <span>Waiting to extract</span>
          <strong>{{ stored }}</strong>
        </div>
        <div>
          <span>AI analyzed</span>
          <strong>{{ workspace.stats.ready }}</strong>
        </div>
        <div :class="{ 'cv-stat-warning': workspace.stats.failed }">
          <span>Needs attention</span>
          <strong>{{ workspace.stats.failed }}</strong>
        </div>
      </div>
      <section class="panel cv-processing-settings">
        <div>
          <h2>Processing limits</h2>
          <p class="cv-caption">Apply to the next text or AI batch.</p>
        </div>
        <div class="cv-model-fields cv-run-settings">
          <div>
            <label for="cv-timeout">Time limit per CV attempt (seconds)</label>
            <input id="cv-timeout" v-model.number="timeoutSeconds" type="number" min="5" max="600" step="1" :disabled="busy" />
          </div>
          <div>
            <label for="cv-attempts">Total attempts per CV</label>
            <input id="cv-attempts" v-model.number="maxAttempts" type="number" min="1" max="5" step="1" :disabled="busy" />
          </div>
        </div>
        <p class="cv-caption">
          These settings apply to the next text or AI batch. A timed-out attempt can retry up to this limit. You can cancel while
          it runs.
        </p>
        <p v-if="!settingsValid" class="cv-text-error">Use 5–600 seconds and 1–5 whole-number attempts.</p>
      </section>
      <div class="cv-action-grid">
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
            <label for="cv-upload">{{ files.length ? files.length + ' files selected' : 'Drop CVs here or choose files' }}</label>
            <p class="cv-caption">PDF or DOCX · 10 MB each · 50 files / 100 MB per upload</p>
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
            <button :disabled="busy || !files.length" @click="upload">{{ busy ? 'Please wait…' : 'Upload CVs' }}</button>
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
              {{ uploadResults.stored }} stored · {{ uploadResults.duplicates }} duplicates ·
              {{ uploadResults.rejected }} rejected
            </summary>
            <ul>
              <li v-for="(result, index) in uploadResults.results" :key="index">
                <strong>{{ result.filename }}</strong>
                <span :class="{ 'cv-text-error': result.status === 'rejected' }">
                  {{ result.message || 'Stored · waiting to extract' }}
                </span>
              </li>
            </ul>
          </details>
        </section>
        <section class="panel cv-extract-panel">
          <div class="cv-section-heading">
            <span class="cv-section-number">02</span>
            <div>
              <h2>Extract text</h2>
              <p class="cv-caption">Read PDF/DOCX text, apply OCR when needed, and save it.</p>
            </div>
          </div>
          <div class="cv-extract-ready">
            <strong>{{ stored }}</strong>
            <span>new CV{{ stored === 1 ? '' : 's' }} ready for extraction</span>
          </div>
          <button class="cv-extract-button" :disabled="!canExtract" @click="process('text')">
            {{ busy ? 'Please wait…' : active.length ? 'Queue latest text extraction' : 'Extract text' }}
            <span v-if="stored && !busy">{{ Math.min(stored, 100) }} CV{{ stored === 1 ? '' : 's' }} →</span>
          </button>
          <p class="cv-caption cv-extract-note">
            Each batch includes up to 100 waiting CVs. Later uploads wait for your next click. Text extraction continues when you
            leave or sign out. AI analysis starts only when you click the next step.
          </p>
        </section>
      </div>
      <section class="panel cv-analysis-panel">
        <div class="cv-section-heading">
          <span class="cv-section-number">03</span>
          <div>
            <h2>Analyze with AI</h2>
            <p class="cv-caption">
              Turn saved text into eight simple text categories. This step is optional and runs separately.
            </p>
          </div>
          <span class="cv-badge cv-state-text_ready">{{ analysisWaiting }} ready for AI</span>
        </div>
        <div class="cv-analysis-controls">
          <div class="cv-model-fields">
            <div>
              <label for="cv-provider">AI provider</label>
              <select id="cv-provider" v-model="provider" :disabled="busy" @change="chooseProvider()">
                <option v-for="item in providers" :key="item.id" :value="item.id" :disabled="!item.configured">
                  {{ item.label }}
                </option>
              </select>
            </div>
            <div>
              <label for="cv-model">Model</label>
              <select id="cv-model" v-model="model" :disabled="busy || modelsLoading">
                <option value="">{{ modelsLoading ? 'Loading models…' : 'Choose a model' }}</option>
                <option v-for="item in models" :key="item.id" :value="item.id">{{ item.name || item.label || item.id }}</option>
              </select>
            </div>
          </div>
          <div class="cv-model-help">
            <p class="cv-caption">
              {{
                selectedProvider?.local
                  ? 'CV text stays with your local model.'
                  : 'CV text is sent to the selected provider to summarize the saved content.'
              }}
            </p>
            <button type="button" class="cv-link-button" :disabled="modelsLoading || busy" @click="chooseProvider(true)">
              Refresh models
            </button>
          </div>
          <p v-if="modelError" class="cv-text-error" role="alert">{{ modelError }}</p>
          <div class="cv-analysis-actions">
            <button :disabled="!canAnalyze || !analysisWaiting" @click="process('analysis')">
              Analyze saved text
              <span v-if="analysisWaiting">· {{ Math.min(analysisWaiting, 100) }} CVs</span>
            </button>
            <button
              class="secondary"
              :disabled="!canAnalyze || !workspace.stats.analysis_failed"
              @click="process('analysis', null, true)"
            >
              Retry failed AI · {{ Math.min(workspace.stats.analysis_failed, 100) }}
            </button>
            <button
              class="secondary"
              :disabled="busy || !settingsValid || !workspace.stats.text_failed"
              @click="process('text', null, true)"
            >
              Retry failed text · {{ Math.min(workspace.stats.text_failed, 100) }}
            </button>
          </div>
        </div>
        <p class="cv-caption cv-next-step">
          Next: use semantic matching to compare CVs with the job description, then score the matches. Each action queues up to
          100 eligible CVs. Completed steps cannot be run again.
        </p>
      </section>
      <section class="panel cv-semantic-panel">
        <div class="cv-section-heading">
          <span class="cv-section-number">04</span>
          <div>
            <h2>Semantic matching</h2>
            <p class="cv-caption">Compare saved CV content with this job description automatically.</p>
          </div>
          <RouterLink class="button secondary" :to="'/scoring/' + workspace.job.id">Scoring &amp; ranking →</RouterLink>
        </div>
        <p v-if="semanticError || semanticConnection" class="notice error" role="alert">
          {{ semanticError || semanticConnection }}
        </p>
        <p v-if="semanticNotice" class="notice" role="status">{{ semanticNotice }}</p>
        <p v-if="semanticData && !semanticData.job.approved" class="notice">
          Save job weights and approve the job description before matching.
        </p>
        <div class="cv-semantic-summary">
          <span
            ><strong>{{ semanticData?.waiting_semantic || 0 }}</strong> waiting to match</span
          >
          <span
            ><strong>{{ semanticData?.eligible_ids.length || 0 }}</strong> matched or close</span
          >
          <span
            ><strong>{{ semanticQueue.length }}</strong> active batches</span
          >
        </div>
        <div class="cv-analysis-actions">
          <button :disabled="!canSemantic || !semanticData?.waiting_semantic" @click="processSemantic()">
            {{ semanticQueue.length ? 'Queue latest semantic batch' : 'Semantic matching' }} ·
            {{ Math.min(semanticData?.waiting_semantic || 0, 100) }}
          </button>
          <button
            class="secondary"
            :disabled="!canSemantic || !semanticData?.semantic_failed"
            @click="processSemantic(null, true)"
          >
            Retry failed semantic · {{ semanticData?.semantic_failed || 0 }}
          </button>
        </div>
        <p class="cv-caption">
          Up to 100 waiting CVs per batch. Use Semantic beside a CV to match it individually. New files wait for your next click.
        </p>
        <div v-if="semanticQueue.length" class="cv-semantic-queue" aria-live="polite">
          <article v-for="(batch, index) in semanticQueue" :key="batch.id">
            <div class="cv-section-heading">
              <strong>{{ batch.status === 'running' ? 'Matching CVs' : 'Queued batch ' + (index + 1) }}</strong
              ><span>{{ batch.progress }}% · {{ batch.total }} CVs</span
              ><button class="secondary" :disabled="semanticBusy" @click="semantic.cancelSearch(batch.id)">
                Cancel semantic batch
              </button>
            </div>
            <progress :value="batch.progress" max="100" aria-label="Semantic matching batch progress"></progress>
            <p class="cv-caption">
              {{ batch.counts.matching + batch.counts.close + batch.counts.unmatched }} processed · {{ batch.counts.failed }} need
              attention · {{ batch.counts.cancelled }} cancelled
            </p>
          </article>
        </div>
      </section>
      <div class="cv-content-grid">
        <div class="cv-files-column">
          <section class="panel cv-files-panel">
            <div class="cv-section-heading cv-library-heading">
              <div>
                <h2>
                  Job CVs
                  <span class="count">{{ workspace.stats.total }}</span>
                </h2>
                <p class="cv-caption">Candidate uploads and your imports, together.</p>
              </div>
              <span class="cv-caption">{{ workspace.stats.queued + workspace.stats.running }} in queue</span>
            </div>
            <div class="cv-file-filters">
              <label class="cv-visually-hidden" for="cv-file-search">Search CV filenames</label>
              <input id="cv-file-search" v-model="search" type="search" placeholder="Search CV filenames" @input="filterFiles" />
              <label class="cv-visually-hidden" for="cv-file-status">CV status</label>
              <select id="cv-file-status" v-model="filter" @change="filterFiles">
                <option value="">All statuses</option>
                <option
                  v-for="status in ['stored', 'text_ready', 'queued', 'running', 'ready', 'failed']"
                  :key="status"
                  :value="status"
                >
                  {{ statusLabel(status) }}
                </option>
              </select>
            </div>
            <div v-if="workspace.files.length" class="table-scroll">
              <table class="data-table cv-file-table">
                <thead>
                  <tr>
                    <th scope="col">CV</th>
                    <th scope="col">Source</th>
                    <th scope="col">Status</th>
                    <th scope="col"><span class="cv-visually-hidden">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="file in workspace.files" :key="file.id">
                    <td>
                      <div class="cv-file-name">
                        <span class="cv-file-type">{{ file.file_type }}</span>
                        <div>
                          <strong>{{ file.filename }}</strong>
                          <small>{{ fileSize(file.size_bytes) }} · {{ dateLabel(file.created_at) }}</small>
                        </div>
                      </div>
                    </td>
                    <td>
                      <span class="cv-source">
                        {{
                          file.source === 'candidate'
                            ? 'Candidate'
                            : file.source === 'synthetic'
                              ? 'Synthetic test'
                              : 'Interviewer'
                        }}
                      </span>
                    </td>
                    <td>
                      <span class="cv-badge" :class="'cv-state-' + file.status">{{ statusLabel(file.status) }}</span>
                      <span class="scr-badge cv-semantic-badge" :class="'scr-' + semanticStates.get(file.id)?.label">{{
                        semanticLabel(semanticStates.get(file.id))
                      }}</span>
                      <small v-if="semanticStates.get(file.id)?.error_message" class="cv-text-error">{{
                        semanticStates.get(file.id).error_message
                      }}</small>
                      <small v-if="file.synthetic_details" class="cv-caption">
                        {{ file.synthetic_details.intended_match }} ·
                        {{ file.synthetic_details.image_based ? 'image-based' : 'native text' }}
                      </small>
                      <small v-if="file.status === 'running'">{{ stageLabel(file.stage) }}</small>
                      <progress
                        v-if="file.status === 'running'"
                        :value="file.progress"
                        max="100"
                        :aria-label="file.filename + ' extraction progress'"
                      ></progress>
                      <small v-if="file.error_message" class="cv-text-error">{{ file.error_message }}</small>
                    </td>
                    <td>
                      <div class="actions">
                        <button class="secondary" :aria-label="'View data for ' + file.filename" @click="viewFile(file)">
                          View
                        </button>
                        <button
                          class="secondary"
                          :disabled="!canSemantic || !semanticStates.get(file.id)?.can_run"
                          :title="semanticLabel(semanticStates.get(file.id))"
                          :aria-label="'Semantic match ' + file.filename"
                          @click="processSemantic(file)"
                        >
                          Semantic
                        </button>
                        <button
                          v-if="['queued', 'running'].includes(semanticStates.get(file.id)?.status)"
                          class="secondary"
                          :disabled="semanticBusy"
                          @click="semantic.cancelMatch(semanticStates.get(file.id).search_id, semanticStates.get(file.id).id)"
                        >
                          Cancel semantic
                        </button>
                        <button
                          v-if="file.status === 'failed'"
                          class="secondary"
                          :disabled="busy || !settingsValid || (file.analysis_status === 'failed' && !canAnalyze)"
                          :aria-label="'Retry ' + file.filename"
                          @click="retryFile(file)"
                        >
                          Retry
                        </button>
                        <button
                          v-if="['queued', 'running'].includes(file.status)"
                          class="secondary"
                          :disabled="busy"
                          @click="cancelFile(file)"
                        >
                          Cancel CV
                        </button>
                        <button
                          v-if="
                            file.text_status === 'ready' &&
                            !['queued', 'running'].includes(file.status) &&
                            file.analysis_status !== 'failed'
                          "
                          class="secondary"
                          :disabled="!canAnalyze || file.analysis_status === 'ready'"
                          @click="process('analysis', file.id)"
                        >
                          {{ file.analysis_status === 'ready' ? 'Analyzed' : 'Analyze' }}
                        </button>
                        <button
                          v-if="file.text_status !== 'failed' && !['queued', 'running'].includes(file.status)"
                          class="secondary"
                          :disabled="busy || !settingsValid || file.text_status === 'ready'"
                          @click="process('text', file.id)"
                        >
                          {{ file.text_status === 'ready' ? 'Text saved' : 'Extract text' }}
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <div v-else class="cv-empty">
              <h3>{{ workspace.stats.total ? 'No CVs match your filters' : 'Your collection is ready' }}</h3>
              <p>
                {{
                  workspace.stats.total ? 'Try another filename or status.' : 'Upload CVs above, or wait for candidates to apply.'
                }}
              </p>
            </div>
            <div v-if="workspace.file_count > 25" class="cv-pagination">
              <span>{{ offset + 1 }}–{{ Math.min(offset + 25, workspace.file_count) }} of {{ workspace.file_count }}</span>
              <div>
                <button class="secondary" :disabled="offset === 0" @click="filePage(-1)">Previous</button>
                <button class="secondary" :disabled="offset + 25 >= workspace.file_count" @click="filePage(1)">Next</button>
              </div>
            </div>
          </section>
          <section v-if="detail || detailLoading" class="panel cv-data-panel">
            <div class="cv-section-heading">
              <div>
                <h2>{{ detail?.filename || 'Loading CV data…' }}</h2>
                <p class="cv-caption">Extracted content and its source evidence</p>
              </div>
              <button class="secondary" @click="cv.closeDetail">Close</button>
            </div>
            <template v-if="detail">
              <div class="cv-data-actions">
                <span class="cv-badge" :class="'cv-state-' + detail.status">{{ statusLabel(detail.status) }}</span>
                <a :href="'/api/v1/cvs/jobs/' + workspace.job.id + '/files/' + detail.id + '/download'" class="button secondary">
                  Download original
                </a>
              </div>
              <p v-if="detail.error_message" class="notice error">{{ detail.error_message }}</p>
              <p v-if="!detail.sections" class="cv-caption">
                {{
                  detail.status === 'stored'
                    ? 'Stored securely. Click Extract text to read this CV.'
                    : 'Extracted content will appear here after processing.'
                }}
              </p>
              <section v-if="matchDetail" class="cv-semantic-evidence">
                <h3>{{ semanticLabel(matchDetail) }} · {{ Math.round((matchDetail.similarity || 0) * 100) }}% relevance</h3>
                <p v-if="matchDetail.stale" class="notice">CV or job content changed. Run Semantic again.</p>
                <details v-for="(row, index) in matchDetail.coverage" :key="index">
                  <summary>{{ row.requirement }}</summary>
                  <p class="cv-caption">{{ row.location }} · {{ Math.round(row.similarity * 100) }}% similarity</p>
                  <blockquote>{{ row.quote }}</blockquote>
                </details>
              </section>
              <template v-if="detail.profile">
                <p v-if="emptyProfile" class="notice">
                  AI found no CV information. Review the original file; it may contain no relevant CV content.
                </p>
                <p class="cv-caption cv-profile-note">
                  AI summaries may contain errors. Review the original CV and saved text. Missing information is left empty.
                </p>
                <details
                  v-for="category in categories"
                  :key="category"
                  class="cv-profile-category"
                  :open="category === 'personal_info'"
                >
                  <summary>{{ category.replace('_', ' ').replace(/^./, (value) => value.toUpperCase()) }}</summary>
                  <p class="cv-summary-text">
                    {{
                      typeof detail.profile[category] === 'string'
                        ? detail.profile[category]
                        : Array.isArray(detail.profile[category])
                          ? detail.profile[category].map((fact) => fact.value).join('; ')
                          : category === 'personal_info' && detail.profile.contact
                            ? detail.profile.contact.map((fact) => fact.value).join('; ')
                            : 'Not found in this CV.'
                    }}
                  </p>
                </details>
              </template>
              <details v-if="detail.sections" class="cv-raw-text">
                <summary>Full extracted text · {{ detail.sections.length }} source sections</summary>
                <article v-for="(section, index) in detail.sections" :key="index">
                  <h3>
                    {{ section.location }}
                    <span v-if="section.method === 'ocr'" class="cv-badge cv-state-ready">OCR</span>
                  </h3>
                  <p>{{ section.text }}</p>
                </article>
              </details>
            </template>
          </section>
        </div>
        <aside class="cv-queue-column" aria-label="Processing queue">
          <section class="panel cv-queue-panel">
            <div class="cv-section-heading">
              <div>
                <h2>
                  Processing queue
                  <span class="count">{{ active.length }}</span>
                </h2>
                <p class="cv-caption">Batches run one after another.</p>
              </div>
            </div>
            <p v-if="active.length && worker && !worker.online" class="notice cv-worker-note" role="status">
              Worker is offline or restarting. Your queued CVs are saved and will resume when it returns.
            </p>
            <div v-if="active.length" class="cv-batch-list">
              <ExtractionBatch
                v-for="(batch, index) in active"
                :key="batch.id"
                :batch="batch"
                :position="index"
                :busy="busy"
                @cancel="cv.cancelBatch"
              />
            </div>
            <div v-else class="cv-queue-empty">
              <span aria-hidden="true">✓</span>
              <h3>No active batches</h3>
              <p class="cv-caption">
                {{
                  stored
                    ? 'Your new CVs are waiting. Start extraction when you’re ready.'
                    : 'You’re up to date. New uploads will wait here until you start extraction.'
                }}
              </p>
            </div>
          </section>
          <section class="panel cv-history-panel">
            <div class="cv-section-heading">
              <div>
                <h2>Recent batches</h2>
                <p class="cv-caption">Saved results and per-file outcomes.</p>
              </div>
            </div>
            <div v-if="history.batches.length" class="cv-batch-list">
              <ExtractionBatch
                v-for="batch in history.batches"
                :key="batch.id"
                :batch="batch"
                history
                :busy="busy"
                @cancel="cv.cancelBatch"
                @retry="retryBatch"
              />
            </div>
            <p v-else class="cv-caption">Completed batches will appear here.</p>
            <div v-if="history.total > 10" class="cv-pagination">
              <button class="secondary" :disabled="historyOffset === 0" @click="batchPage(-1)">Newer</button>
              <button class="secondary" :disabled="historyOffset + 10 >= history.total" @click="batchPage(1)">Older</button>
            </div>
          </section>
        </aside>
      </div>
    </template>
  </div>
</template>
