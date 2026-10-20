<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listRecords, request } from '../../services/api.js'
import { usePostInterview } from '../../composables/usePostInterview.js'
import BulkReviewList from '../../components/BulkReviewList.vue'
import DetailsDrawer from '../../components/DetailsDrawer.vue'
import QAResults from './QAResults.vue'
import ClaimResults from './ClaimResults.vue'
import ScoreResults from './ScoreResults.vue'
import QualityResults from './QualityResults.vue'
import './post-interview.css'

const route = useRoute(),
  router = useRouter(),
  analysis = usePostInterview()
const { workspace, loading, error } = analysis
const jobs = ref([]),
  jobId = ref(''),
  providers = ref([]),
  models = ref([]),
  catalogError = ref(''),
  modelsLoading = ref(false)
const settings = ref({ provider: '', model: '', timeout_seconds: 120, max_attempts: 3 })
const activeKind = ref('qa')
const kinds = {
  qa: 'Question and answer analysis',
  claims: 'CV claim verification',
  scores: 'Interview scoring',
  quality: 'Interview quality',
}
const current = computed(() => workspace.value?.analyses.find((row) => row.kind === activeKind.value))
const canProcess = computed(() =>
  Boolean(
    settings.value.provider &&
      settings.value.model &&
      settings.value.timeout_seconds >= 5 &&
      settings.value.timeout_seconds <= 600 &&
      settings.value.max_attempts >= 1 &&
      settings.value.max_attempts <= 5,
  ),
)
let catalogVersion = 0,
  stopped = false
async function loadModels() {
  const version = ++catalogVersion
  models.value = []
  settings.value.model = ''
  catalogError.value = ''
  if (!settings.value.provider) return
  modelsLoading.value = true
  try {
    const rows = await request('/ai/models?provider=' + encodeURIComponent(settings.value.provider))
    if (!stopped && version === catalogVersion) models.value = rows
  } catch (exception) {
    if (!stopped && version === catalogVersion) catalogError.value = exception.message
  } finally {
    if (!stopped && version === catalogVersion) modelsLoading.value = false
  }
}
watch(
  () => route.params.interviewId,
  async (id) => {
    await analysis.load(id)
    if (workspace.value && id === route.params.interviewId) jobId.value = workspace.value.job_id
  },
  { immediate: true },
)
function selectJob() {
  router.push('/interview-analysis')
  analysis.load('')
}
function view(id) {
  router.push('/interview-analysis/' + id)
}
function closeDetails() {
  router.push('/interview-analysis')
}
function refreshDetails() {
  if (workspace.value) analysis.refresh()
}
onMounted(async () => {
  try {
    const values = await Promise.all([listRecords('jobs'), request('/ai/providers')])
    if (!stopped) {
      jobs.value = values[0]
      providers.value = values[1]
    }
  } catch (exception) {
    if (!stopped) error.value = exception.message
  }
})
onUnmounted(() => {
  stopped = true
  catalogVersion++
  analysis.stop()
})
</script>

<template>
  <div class="post-interview-page">
    <header class="page-header">
      <h1>Interview analysis</h1>
      <p class="muted">
        Select a job, then process one interview or a selected batch. Open saved results from the list.
      </p>
    </header>
    <section class="panel">
      <label
        >Job<select v-model="jobId" @change="selectJob">
          <option value="">Choose a job</option>
          <option v-for="job in jobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select></label
      >
    </section>
    <nav class="analysis-tabs" aria-label="Analysis features">
      <button
        v-for="(label, kind) in kinds"
        :key="kind"
        type="button"
        :aria-pressed="activeKind === kind"
        :class="{ selected: activeKind === kind }"
        @click="activeKind = kind"
      >
        {{ label }}
      </button>
    </nav>
    <section v-if="jobId" class="panel analysis-controls">
      <h2>Processing settings</h2>
      <div class="analysis-settings">
        <label
          >Text AI provider<select v-model="settings.provider" @change="loadModels">
            <option value="">Choose provider</option>
            <option
              v-for="provider in providers"
              :key="provider.id"
              :value="provider.id"
              :disabled="!provider.configured"
            >
              {{ provider.label }}{{ provider.configured ? '' : ' (not configured)' }}
            </option>
          </select></label
        >
        <label
          >Model<select v-model="settings.model" :disabled="modelsLoading">
            <option value="">{{ modelsLoading ? 'Loading...' : 'Choose text model' }}</option>
            <option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option>
          </select></label
        >
        <label
          >Seconds per attempt<input
            v-model.number="settings.timeout_seconds"
            type="number"
            min="5"
            max="600" /></label
        ><label
          >Total attempts<input v-model.number="settings.max_attempts" type="number" min="1" max="5"
        /></label>
      </div>
      <p v-if="catalogError" class="notice error" role="alert">{{ catalogError }}</p>
      <p v-if="!canProcess" class="muted">Choose a configured text model to enable processing.</p>
    </section>
    <BulkReviewList
      :job-id="jobId"
      :kind="activeKind"
      :settings="settings"
      :can-process="canProcess"
      @view="view"
      @updated="refreshDetails"
    />
    <DetailsDrawer
      :open="Boolean(route.params.interviewId)"
      title="Interview analysis details"
      @close="closeDetails"
    >
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-if="loading" class="muted" role="status">Loading saved findings...</p>
      <div v-if="workspace" class="analysis-compact"
        ><header class="analysis-heading">
          <div>
            <h2>{{ workspace.candidate_name }}</h2>
            <p>{{ workspace.job_title }} · {{ kinds[activeKind] }}</p>
          </div>
          <RouterLink class="button secondary" :to="'/interviews/' + workspace.interview_id"
            >Open saved room</RouterLink
          >
        </header>
        <p v-if="workspace.transcript_error" class="notice">{{ workspace.transcript_error }}</p>
        <p v-if="workspace.review_required" class="notice">
          This older transcript has mixed speakers. Correct them in the saved interview room.
        </p>
        <div v-if="current" class="panel">
          <strong>{{ current.status }} · {{ current.progress }}%</strong
          ><progress :value="current.progress" max="100" aria-label="Analysis progress"></progress>
          <p v-if="current.error_message" class="notice error">{{ current.error_message }}</p>
          <p v-if="current.stale" class="notice">
            Sources changed. Select this interview under Needs attention to update its results.
          </p>
        </div>
        <p v-else class="muted">
          No saved {{ kinds[activeKind].toLowerCase() }} yet. Select this interview above to process it.
        </p>
        <QAResults
          v-if="activeKind === 'qa' && current?.result && current.source"
          :result="current.result"
          :source="current.source"
        />
        <ClaimResults
          v-if="activeKind === 'claims' && current?.result && current.source"
          :result="current.result"
          :source="current.source"
        />
        <ScoreResults
          v-if="activeKind === 'scores' && current?.result && current.source"
          :result="current.result"
          :source="current.source"
        />
        <QualityResults
          v-if="activeKind === 'quality' && current?.result && current.source"
          :result="current.result"
          :source="current.source"
        />
      </div>
    </DetailsDrawer>
  </div>
</template>
