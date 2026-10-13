<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { listRecords, request } from '../../services/api.js'
import { usePostInterview } from '../../composables/usePostInterview.js'
import QAResults from './QAResults.vue'
import ClaimResults from './ClaimResults.vue'
import ScoreResults from './ScoreResults.vue'
import QualityResults from './QualityResults.vue'
import './post-interview.css'

const route = useRoute(),
  router = useRouter()
const analysis = usePostInterview()
const { workspace, loading, busy, error } = analysis
const interviews = ref([]),
  providers = ref([]),
  models = ref([]),
  catalogError = ref(''),
  modelsLoading = ref(false)
const settings = ref({ provider: '', model: '', timeout_seconds: 120, max_attempts: 3 })
const activeKind = ref('qa')
const jobId = ref('')
const analysisJobs = computed(() => [
  ...new Map(interviews.value.map((row) => [row.job_id, { id: row.job_id, title: row.job_title }])).values()
])
const jobInterviews = computed(() => interviews.value.filter((row) => row.job_id === jobId.value))
function selectJob() {
  router.push('/interview-analysis')
}
let catalogVersion = 0,
  stopped = false
const current = computed(() => workspace.value?.analyses.find((row) => row.kind === activeKind.value))
const running = computed(() => ['queued', 'running', 'retry_wait'].includes(current.value?.status))
const needsReview = computed(
  () =>
    workspace.value &&
    (workspace.value.review_required ||
      (!workspace.value.review && workspace.value.turns.some((row) => row.speaker === 'mixed')))
)
const ready = computed(
  () =>
    workspace.value?.status === 'completed' &&
    workspace.value.turns.length &&
    !workspace.value.transcript_error &&
    !needsReview.value &&
    (activeKind.value !== 'claims' || workspace.value.cv_ready)
)
const stages = ['queued', 'prepare', 'analyze', 'validate', 'complete']
const stageLabels = ['Queued', 'Prepare sources', 'Analyze', 'Check evidence', 'Saved']
const time = (ms) => Math.floor(ms / 60000) + ':' + String(Math.floor(ms / 1000) % 60).padStart(2, '0')
watch(
  () => route.params.interviewId,
  (id) => {
    const chosen = interviews.value.find((row) => row.id === id)
    if (chosen) jobId.value = chosen.job_id
    analysis.load(id)
  },
  { immediate: true }
)
async function loadModels() {
  const version = ++catalogVersion
  models.value = []
  settings.value.model = ''
  catalogError.value = ''
  if (!settings.value.provider) return
  modelsLoading.value = true
  try {
    const value = await request('/ai/models?provider=' + encodeURIComponent(settings.value.provider))
    if (version === catalogVersion && !stopped) models.value = value
  } catch (exception) {
    if (version === catalogVersion && !stopped) catalogError.value = exception.message
  } finally {
    if (version === catalogVersion && !stopped) modelsLoading.value = false
  }
}
onMounted(async () => {
  try {
    const values = await Promise.all([listRecords('post-interview'), request('/ai/providers')])
    if (!stopped) {
      interviews.value = values[0]
      jobId.value = interviews.value.find((row) => row.id === route.params.interviewId)?.job_id || ''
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
      <span class="analysis-eyebrow">Post-interview workspace</span>
      <h1>Interview analysis</h1>
      <p>Review the conversation, explore answers and follow each finding back to its source.</p>
    </header>
    <section class="panel interview-picker compact-fields">
      <div>
        <label for="analysis-job">Job</label
        ><select id="analysis-job" v-model="jobId" @change="selectJob">
          <option value="">Choose a job</option>
          <option v-for="job in analysisJobs" :key="job.id" :value="job.id">{{ job.title }}</option>
        </select>
      </div>
      <div>
        <label for="analysis-interview">Candidate / completed interview</label
        ><select
          id="analysis-interview"
          :value="route.params.interviewId || ''"
          :disabled="!jobId"
          @change="
            router.push($event.target.value ? '/interview-analysis/' + $event.target.value : '/interview-analysis')
          "
        >
          <option value="">Choose a candidate</option>
          <option v-for="item in jobInterviews" :key="item.id" :value="item.id">
            {{ item.candidate_name }} - {{ new Date(item.ended_at).toLocaleDateString() }}
          </option>
        </select>
      </div>
      <p v-if="!interviews.length" class="muted">Complete an interview and save its transcript to begin.</p>
    </section>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">Loading interview…</p>
    <template v-if="workspace">
      <header class="analysis-heading">
        <div>
          <h2>{{ workspace.candidate_name }}</h2>
          <span v-if="workspace.synthetic" class="pill">Dummy interview</span>
          <p>{{ workspace.job_title }} · Job version {{ workspace.job_version }}</p>
        </div>
        <RouterLink class="button secondary" :to="'/interviews/' + workspace.interview_id">Open saved room</RouterLink>
      </header>
      <p v-if="workspace.transcript_error" class="notice" role="status">{{ workspace.transcript_error }}</p>
      <p v-if="needsReview" class="notice">
        This older transcript contains mixed or unknown speakers. Correct labels in the saved interview room. New
        interviews label the two WebRTC audio tracks automatically.
      </p>
      <nav class="analysis-tabs" aria-label="Analysis features">
        <button
          v-for="(label, kind) in workspace.features"
          :key="kind"
          type="button"
          :aria-pressed="activeKind === kind"
          :class="{ selected: activeKind === kind }"
          @click="activeKind = kind"
        >
          {{ label }}
        </button>
      </nav>
      <p v-if="activeKind === 'claims' && !workspace.cv_ready" class="notice">
        Claim verification needs a linked CV with extracted text.
        <RouterLink :to="'/cv-library/' + workspace.job_id">Open CV library</RouterLink>
      </p>
      <section class="panel analysis-controls">
        <div class="analysis-row">
          <div>
            <h2>{{ workspace.features[activeKind] }}</h2>
            <p class="muted">An explicit background action. You can leave this page while it runs.</p>
          </div>
          <button type="button" class="secondary" @click="analysis.refresh">Refresh</button>
        </div>
        <div class="analysis-settings">
          <div>
            <label for="analysis-provider">Text AI provider</label
            ><select
              id="analysis-provider"
              v-model="settings.provider"
              :disabled="busy || running"
              @change="loadModels"
            >
              <option value="">Choose provider</option>
              <option
                v-for="provider in providers"
                :key="provider.id"
                :value="provider.id"
                :disabled="!provider.configured"
              >
                {{ provider.label }}{{ provider.configured ? '' : ' · Not configured' }}
              </option>
            </select>
          </div>
          <div>
            <label for="analysis-model">Model</label
            ><select id="analysis-model" v-model="settings.model" :disabled="modelsLoading || busy || running">
              <option value="">{{ modelsLoading ? 'Loading models…' : 'Choose text model' }}</option>
              <option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option>
            </select>
          </div>
          <div>
            <label for="analysis-timeout">Seconds per attempt</label
            ><input
              id="analysis-timeout"
              v-model.number="settings.timeout_seconds"
              type="number"
              min="5"
              max="600"
              :disabled="busy || running"
            />
          </div>
          <div>
            <label for="analysis-attempts">Total attempts</label
            ><input
              id="analysis-attempts"
              v-model.number="settings.max_attempts"
              type="number"
              min="1"
              max="5"
              :disabled="busy || running"
            />
          </div>
        </div>
        <p v-if="catalogError" role="alert" class="notice error">{{ catalogError }}</p>
        <p v-if="!ready" class="muted">
          Finish the interview and save all captions to enable analysis. Correct any older mixed labels in the saved
          room.
        </p>
        <div class="actions">
          <button
            :disabled="
              busy ||
              running ||
              !ready ||
              !settings.model ||
              settings.timeout_seconds < 5 ||
              settings.timeout_seconds > 600 ||
              settings.max_attempts < 1 ||
              settings.max_attempts > 5
            "
            @click="analysis.act(activeKind, settings)"
          >
            {{
              current?.result ? 'Run again' : current?.status === 'failed' ? 'Retry analysis' : 'Run analysis'
            }}</button
          ><button v-if="running" class="secondary" :disabled="busy" @click="analysis.act(activeKind + '/cancel')">
            Cancel analysis
          </button>
        </div>
        <div v-if="current" class="analysis-progress" role="status">
          <div class="analysis-row">
            <strong>{{ current.status.replace('_', ' ') }}</strong
            ><span>{{ current.progress }}% · Attempt {{ current.attempts }}/{{ current.max_attempts }}</span>
          </div>
          <progress :value="current.progress" max="100" aria-label="Analysis progress"></progress>
          <ol class="analysis-stepper">
            <li
              v-for="(stage, index) in stages"
              :key="stage"
              :class="{ reached: stages.indexOf(current.stage) >= index }"
            >
              {{ stageLabels[index] }}
            </li>
          </ol>
          <p>{{ current.provider }} · {{ current.model }}</p>
          <p v-if="current.error_message" class="notice error">{{ current.error_message }}</p>
          <p v-if="current.stale" class="notice">
            Sources have changed. Review the transcript and run again before using these findings.
          </p>
        </div>
      </section>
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
    </template>
  </div>
</template>
