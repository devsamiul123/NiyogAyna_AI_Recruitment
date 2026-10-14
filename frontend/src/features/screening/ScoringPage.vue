<script setup>
import './screening.css'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useScreening } from '../../composables/useScreening.js'
import { useCVWorkspace } from '../../composables/useCVWorkspace.js'
import CandidateScoreDetails from './CandidateScoreDetails.vue'
import DummyTranscripts from './DummyTranscripts.vue'
const route = useRoute()
const router = useRouter()
const screen = useScreening('scoring')
const catalog = useCVWorkspace()
const { data, ranks, batches, shortlist, loading, busy, error, connectionError, notice, detail, detailLoading } = screen
const { jobs, providers, models, modelsLoading, modelError } = catalog
const provider = ref('ollama')
const model = ref('')
const selected = ref([])
const timeout = ref(120)
const attempts = ref(3)
const query = ref('')
const emailOnly = ref(false)
const cohort = ref('')
const offset = ref(0)
const shortlistOffset = ref(0)
const contactBusy = ref(false)
const copied = ref('')
const titles = {
  technical_skills: 'Skills',
  relevant_experience: 'Experience',
  qualifications: 'Qualifications'
}
const stages = {
  queued: 'Queued',
  preparing: 'Preparing evidence',
  summarizing: 'Summarizing CV',
  contact: 'Reading contact information',
  scoring: 'Scoring job evidence',
  retry_wait: 'Waiting to retry',
  complete: 'Score saved',
  failed: 'Needs attention',
  cancelled: 'Cancelled'
}
const active = computed(() => batches.value.filter((batch) => ['queued', 'running'].includes(batch.status)))
const available = computed(() => shortlist.value.candidates || [])
const settingsValid = computed(
  () =>
    Number.isInteger(timeout.value) &&
    timeout.value >= 5 &&
    timeout.value <= 600 &&
    Number.isInteger(attempts.value) &&
    attempts.value >= 1 &&
    attempts.value <= 5
)
const blocked = computed(
  () => new Set((data.value?.eligible_ids || []).filter((id) => !data.value?.scorable_ids?.includes(id)))
)
const scoringReady = computed(
  () =>
    !busy.value &&
    !modelsLoading.value &&
    !!model.value &&
    settingsValid.value &&
    data.value?.job.approved &&
    data.value?.search &&
    !data.value.search.stale
)
const canScore = computed(
  () =>
    !busy.value &&
    !modelsLoading.value &&
    model.value &&
    settingsValid.value &&
    selected.value.length &&
    selected.value.every((id) => !blocked.value.has(id)) &&
    data.value?.job.approved &&
    data.value?.search &&
    !data.value.search.stale
)
const cohorts = computed(() =>
  [
    ...new Map(
      batches.value
        .map((batch) => [
          batch.job_version + batch.provider + batch.model,
          {
            id: batch.id,
            label: 'v' + batch.job_version + ' · ' + batch.provider + ' / ' + batch.model
          }
        ])
        .reverse()
    ).values()
  ].reverse()
)
const topScore = computed(() => ranks.value.candidates[0]?.result.total_score)
let stopped = false
let searchTimer
async function chooseProvider() {
  model.value = ''
  await catalog.chooseProvider(provider.value)
  if (!stopped) model.value = models.value[0]?.id || ''
}
async function selectJob() {
  selected.value =
    typeof route.query.cvs === 'string' ? [...new Set(route.query.cvs.split(',').filter(Boolean))].slice(0, 100) : []
  query.value = cohort.value = ''
  emailOnly.value = false
  offset.value = shortlistOffset.value = 0
  await screen.load(route.params.jobId)
  if (route.query.search && data.value?.search?.id !== route.query.search) {
    selected.value = []
    notice.value = 'Semantic results changed. Review the current matches before scoring.'
  }
}
function toggle(item) {
  if (!item.eligible || blocked.value.has(item.cv_id)) return
  selected.value = selected.value.includes(item.cv_id)
    ? selected.value.filter((id) => id !== item.cv_id)
    : [...selected.value, item.cv_id].slice(0, 100)
}
function selectEligible() {
  selected.value = available.value.filter((item) => !blocked.value.has(item.cv_id)).map((item) => item.cv_id)
}
async function scoreSelected(ids = selected.value) {
  if (!scoringReady.value || !ids.length) return
  const batch = await screen.score({
    search_id: data.value.search.id,
    cv_ids: ids,
    provider: provider.value,
    model: model.value,
    timeout_seconds: timeout.value,
    max_attempts: attempts.value
  })
  if (batch) {
    selected.value = []
    cohort.value = batch.id
    offset.value = 0
    await screen.filterRanks({ cohort: batch.id, offset: 0 })
  }
}
function failedEligible(batch) {
  return batch.items
    .filter(
      (item) =>
        item.status === 'failed' && data.value?.eligible_ids.includes(item.cv_id) && !blocked.value.has(item.cv_id)
    )
    .map((item) => item.cv_id)
}
async function retryFailed(batch) {
  const ids = failedEligible(batch)
  if (!ids.length || !data.value?.search || data.value.search.stale || !settingsValid.value) return
  await screen.score({
    search_id: data.value.search.id,
    cv_ids: ids,
    provider: provider.value,
    model: model.value,
    timeout_seconds: timeout.value,
    max_attempts: attempts.value
  })
}
function filterRanks() {
  clearTimeout(searchTimer)
  offset.value = 0
  searchTimer = setTimeout(
    () =>
      screen.filterRanks({
        query: query.value,
        cohort: cohort.value,
        email_only: emailOnly.value,
        offset: 0
      }),
    300
  )
}
async function page(direction) {
  offset.value += direction * 50
  await screen.filterRanks({ offset: offset.value })
}
async function shortlistPage(direction) {
  shortlistOffset.value += direction * 25
  await screen.filterShortlist(shortlistOffset.value)
}
async function copyEmail(candidate) {
  try {
    await navigator.clipboard.writeText(candidate.contact.email)
    copied.value = candidate.id
  } catch {
    error.value = 'Copy is unavailable. Open the candidate details to select the email address.'
  }
}
async function saveContact(cvId, values) {
  contactBusy.value = true
  error.value = ''
  await screen.saveContact(cvId, values)
  contactBusy.value = false
}
watch(blocked, (ids) => {
  selected.value = selected.value.filter((id) => !ids.has(id))
})
watch(() => route.params.jobId, selectJob)
watch(
  () => data.value?.search?.stale,
  (stale) => {
    if (stale) selected.value = []
  }
)
watch(
  () => data.value?.scorable_ids,
  (ids) => {
    if (ids) selected.value = selected.value.filter((id) => ids.includes(id))
  }
)
onMounted(async () => {
  await catalog.load()
  if (stopped) return
  provider.value =
    providers.value.find((item) => item.configured && item.local)?.id ||
    providers.value.find((item) => item.configured)?.id ||
    'ollama'
  await Promise.all([selectJob(), chooseProvider()])
})
onUnmounted(() => {
  stopped = true
  clearTimeout(searchTimer)
  screen.stop()
  catalog.stop()
})
</script>
<template>
  <div class="scr-workspace scr-scoring-page">
    <header class="page-header scr-page-header">
      <div>
        <p class="eyebrow">PRE-INTERVIEW / SCORING &amp; RANKING</p>
        <h1>{{ data?.job.title || 'Scoring & ranking' }}</h1>
        <p class="muted">Turn selected matches into a clear, evidence-based candidate ranking.</p>
      </div>
      <div class="scr-job-selector">
        <RouterLink v-if="route.params.jobId" :to="{ path: '/interviews', query: { job: route.params.jobId } }" class="button secondary">Schedule interviews</RouterLink>
        <label for="scoring-job">Job collection</label>
        <select
          id="scoring-job"
          :value="route.params.jobId || ''"
          @change="router.push('/scoring/' + $event.target.value)"
        >
          <option value="">Choose a job</option>
          <option v-for="job in jobs" :key="job.id" :value="job.id">
            {{ job.title }}
          </option>
        </select>
        <RouterLink
          v-if="route.params.jobId"
          :to="{
            path: '/cv-library/' + route.params.jobId
          }"
        >
          ← Back to Applied Jobs
        </RouterLink>
      </div>
    </header>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="connectionError" class="notice error" role="alert">
      {{ connectionError }}
      <button class="secondary" @click="screen.refresh">Refresh</button>
    </p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <p v-if="loading" class="muted">Loading candidate scores…</p>
    <section v-if="!route.params.jobId" class="panel scr-empty">
      <h2>Choose a job to start</h2>
      <p>Select a collection above, or run Semantic matching in Applied Jobs.</p>
      <RouterLink class="button secondary" to="/cv-library">Open Applied Jobs →</RouterLink>
    </section>
    <template v-if="data">
      <p v-if="!data.job.approved" class="notice">
        Approve the latest job and save weights before scoring.
        <RouterLink :to="'/jobs/' + data.job.id + '/weights'">Review weights →</RouterLink>
      </p>
      <div class="scr-stats">
        <div>
          <span>Ranked candidates</span>
          <strong>{{ ranks.scored_total }}</strong>
        </div>
        <div>
          <span>Top visible score</span>
          <strong class="scr-teal">
            {{ topScore === undefined ? '—' : topScore.toFixed(1) }}
            <small v-if="topScore !== undefined">/100</small>
          </strong>
        </div>
        <div>
          <span>Email available</span>
          <strong>
            {{ ranks.email_available }}
            <small>/ {{ ranks.scored_total }}</small>
          </strong>
        </div>
        <div>
          <span>Active scoring batches</span>
          <strong>{{ active.length }}</strong>
        </div>
      </div>
      <div class="scr-scoring-layout compact-scoring-layout">
        <main>
          <section class="panel scr-ranking-panel">
            <div class="scr-section-heading">
              <div>
                <h2>Ranked candidates</h2>
                <a class="text-button" href="#synthetic-interviews">Generate synthetic interviews</a>
                <p class="scr-caption">
                  {{
                    ranks.cohort
                      ? 'Job v' + ranks.cohort.job_version + ' · ' + ranks.cohort.provider + ' / ' + ranks.cohort.model
                      : 'Scores appear here as selected candidates complete.'
                  }}
                </p>
              </div>
              <a
                v-if="ranks.scored_total"
                class="button secondary"
                :href="
                  '/api/v1/screening/jobs/' + data.job.id + '/ranking/export' + (cohort ? '?cohort=' + cohort : '')
                "
              >
                Export contacts &amp; scores
              </a>
            </div>
            <p v-if="ranks.cohort?.stale" class="notice">
              Historical results. The job has changed; current ranking requires refreshed matching and scoring.
            </p>
            <div class="scr-rank-filters">
              <label class="scr-sr-only" for="rank-search">Search ranked candidates</label>
              <input
                id="rank-search"
                v-model="query"
                type="search"
                placeholder="Search name, email or CV"
                @input="filterRanks"
              />
              <label class="scr-sr-only" for="score-cohort">Scoring cohort</label>
              <select id="score-cohort" v-model="cohort" @change="filterRanks">
                <option value="">Latest current scoring model</option>
                <option v-for="item in cohorts" :key="item.id" :value="item.id">
                  {{ item.label }}
                </option>
              </select>
            </div>
            <div class="scr-weight-legend">
              <span v-for="(weight, key) in ranks.cohort?.weights || data.job.weights || {}" :key="key">
                <i :class="'scr-color-' + key"></i>
                {{ titles[key] }} {{ weight }}%
              </span>
              <label>
                <input v-model="emailOnly" type="checkbox" @change="filterRanks" />
                With email only
              </label>
            </div>
            <div v-if="ranks.candidates.length" class="scr-ranked-list">
              <article
                v-for="candidate in ranks.candidates"
                :key="candidate.id"
                class="scr-ranked-card"
                :class="{ 'scr-top-ranked': candidate.rank === 1 }"
              >
                <div class="scr-rank-number">
                  {{ String(candidate.rank).padStart(2, '0') }}
                </div>
                <div class="scr-candidate-info">
                  <div class="scr-candidate-title">
                    <button class="scr-candidate-name" @click="screen.openDetail(candidate.id)">
                      {{ candidate.contact.name || 'Name not found · ' + candidate.filename }}
                    </button>
                    <span class="scr-badge" :class="'scr-' + candidate.match.label">
                      {{ candidate.match.label === 'matching' ? 'Match' : 'Close match' }}
                    </span>
                  </div>
                  <div class="scr-candidate-contact">
                    <span>{{ candidate.contact.email || 'Email missing · review contact' }}</span>
                    <span v-if="candidate.contact.phone">{{ candidate.contact.phone }}</span>
                    <button
                      v-if="candidate.contact.email"
                      class="scr-link-button"
                      :aria-label="'Copy email for ' + (candidate.contact.name || candidate.filename)"
                      @click="copyEmail(candidate)"
                    >
                      {{ copied === candidate.id ? 'Copied' : 'Copy email' }}
                    </button>
                  </div>
                  <p class="scr-candidate-highlight" :title="candidate.result.exceptional_highlight">
                    {{ candidate.result.exceptional_highlight }}
                  </p>
                  <div class="scr-weighted-bar" :aria-label="'Weighted score ' + candidate.result.total_score">
                    <span
                      v-for="(dimension, key) in candidate.result.dimensions"
                      :key="key"
                      :class="'scr-color-' + key"
                      :style="{ width: dimension.contribution + '%' }"
                      :title="titles[key] + ': ' + dimension.score + '/100, ' + dimension.weight + '% weight'"
                    ></span>
                  </div>
                  <div class="scr-dimension-labels">
                    <span v-for="(dimension, key) in candidate.result.dimensions" :key="key">
                      {{ titles[key] }}
                      <strong>{{ dimension.score }}</strong>
                    </span>
                  </div>
                </div>
                <div class="scr-candidate-score">
                  <strong>{{ candidate.result.total_score.toFixed(1) }}</strong>
                  <small>/100 weighted</small>
                  <button
                    class="secondary"
                    :aria-label="'Review ' + (candidate.contact.name || candidate.filename)"
                    @click="screen.openDetail(candidate.id)"
                  >
                    Review →
                  </button>
                </div>
              </article>
            </div>
            <div v-else class="scr-empty">
              <div class="scr-empty-icon">▤</div>
              <h3>
                {{
                  ranks.scored_total
                    ? 'No candidates match your filters'
                    : 'Your ranking is ready for its first candidates'
                }}
              </h3>
              <p>
                {{
                  ranks.scored_total
                    ? 'Try another name or email filter.'
                    : 'Select matching or close-matching CVs, choose a model and start scoring.'
                }}
              </p>
              <RouterLink
                v-if="!data.search"
                class="button secondary"
                :to="{
                  path: '/cv-library/' + data.job.id,
                  query: { view: 'matching' }
                }"
              >
                Find matching CVs →
              </RouterLink>
            </div>
            <div v-if="ranks.total > 50" class="scr-pagination">
              <span>{{ offset + 1 }}–{{ Math.min(offset + 50, ranks.total) }} of {{ ranks.total }}</span>
              <div>
                <button class="secondary" :disabled="offset === 0" @click="page(-1)">Previous</button>
                <button class="secondary" :disabled="offset + 50 >= ranks.total" @click="page(1)">Next</button>
              </div>
            </div>
            <p class="scr-caption scr-ranking-note">
              Scores use one job version, saved weights and scoring model. Equal scores share a rank. Review original
              evidence and contact details before proceeding.
            </p>
          </section>

          <section class="panel scr-shortlist-panel">
            <div class="scr-section-heading">
              <div>
                <h2>
                  Choose candidates to score <span class="count">{{ shortlist.total }}</span>
                </h2>
                <p class="scr-caption">
                  Only matching and close-matching CVs waiting for a score. Completed CVs move to Ranked candidates.
                </p>
              </div>
              <button
                class="secondary"
                :disabled="!data.scorable_ids?.length"
                @click="selected = data.scorable_ids.slice(0, 100)"
              >
                Select batch · {{ Math.min(data.scorable_ids?.length || 0, 100) }}
              </button>
            </div>
            <div v-if="available.length" class="scr-shortlist">
              <div v-for="item in available" :key="item.id" class="scr-shortlist-row">
                <label
                  ><input
                    type="checkbox"
                    :checked="selected.includes(item.cv_id)"
                    :disabled="blocked.has(item.cv_id) || (selected.length >= 100 && !selected.includes(item.cv_id))"
                    @change="toggle(item)"
                  />
                  <div>
                    <strong>{{ item.filename }}</strong
                    ><small
                      >{{ item.label === 'matching' ? 'Matching CV' : 'Close-matching CV' }} ·
                      {{ Math.round((item.similarity || 0) * 100) }}% similarity</small
                    >
                  </div></label
                >
                <button
                  class="secondary"
                  :disabled="!scoringReady"
                  :aria-label="'Score ' + item.filename"
                  @click="scoreSelected([item.cv_id])"
                >
                  Score CV
                </button>
              </div>
            </div>
            <div v-else class="scr-empty">
              <h3>No CVs waiting to score</h3>
              <p>Run Semantic in CV Library for new CVs. Scored candidates appear in Ranked candidates.</p>
            </div>
            <div v-if="shortlist.total > 25 || shortlistOffset" class="scr-pagination">
              <span
                >{{ shortlistOffset + 1 }}–{{ Math.min(shortlistOffset + 25, shortlist.total) }} of
                {{ shortlist.total }}</span
              >
              <div>
                <button class="secondary" :disabled="!shortlistOffset" @click="shortlistPage(-1)">Previous</button
                ><button
                  class="secondary"
                  :disabled="shortlistOffset + 25 >= shortlist.total"
                  @click="shortlistPage(1)"
                >
                  Next
                </button>
              </div>
            </div>
            <RouterLink class="scr-link-button" :to="'/cv-library/' + data.job.id">Open Applied Jobs →</RouterLink>
            <div class="scr-score-controls compact-score-controls">
              <div class="scr-section-heading">
                <div>
                  <h2>Score selected CVs</h2>
                  <p class="scr-caption">{{ selected.length }} selected · unmatched CVs stay excluded</p>
                </div>
              </div>
              <div class="compact-fields">
                <div>
                  <label for="scoring-provider">Scoring provider</label>
                  <select id="scoring-provider" v-model="provider" :disabled="busy" @change="chooseProvider">
                    <option v-for="item in providers" :key="item.id" :value="item.id" :disabled="!item.configured">
                      {{ item.label }}
                    </option>
                  </select>
                </div>
                <div>
                  <label for="scoring-model">Scoring model</label>
                  <select id="scoring-model" v-model="model" :disabled="busy || modelsLoading">
                    <option value="">
                      {{ modelsLoading ? 'Loading models…' : 'Choose a model' }}
                    </option>
                    <option v-for="item in models" :key="item.id" :value="item.id">
                      {{ item.name || item.label || item.id }}
                    </option>
                  </select>
                </div>
                <div>
                  <label for="score-timeout">Seconds per CV attempt</label>
                  <input id="score-timeout" v-model.number="timeout" type="number" min="5" max="600" />
                </div>
                <div>
                  <label for="score-attempts">Total attempts</label>
                  <input id="score-attempts" v-model.number="attempts" type="number" min="1" max="5" />
                </div>
              </div>
              <p v-if="modelError" class="notice error">{{ modelError }}</p>
              <p class="scr-caption">
                {{
                  providers.find((item) => item.id === provider)?.local
                    ? 'Evidence stays with your local model.'
                    : 'Selected CV evidence is sent to this provider.'
                }}
              </p>
              <p v-if="!settingsValid" class="notice error">Use 5–600 seconds and 1–5 whole-number attempts.</p>
              <button class="scr-primary-action" :disabled="!canScore" @click="scoreSelected()">
                {{ busy ? 'Please wait…' : 'Score ' + selected.length + ' selected CVs' }}
              </button>
              <p class="scr-caption">
                Scoring, contact extraction and profile summaries run in the background. You can leave or sign out.
              </p>
            </div>
          </section>
          <DummyTranscripts
            :job-id="String(data.job.id)" :revision="ranks.candidates.map(candidate => candidate.id).join(',')"
          />
        </main>
        <aside>
          <section class="panel scr-scoring-queue">
            <h2>Scoring queue</h2>
            <p v-if="!active.length" class="scr-caption">No active batches.</p>
            <article v-for="batch in active" :key="batch.id" class="scr-queue-card">
              <div class="scr-section-heading">
                <strong>{{ batch.status === 'running' ? 'Scoring candidates' : 'Queued' }}</strong>
                <span>{{ batch.progress }}%</span>
              </div>
              <progress :value="batch.progress" max="100" aria-label="Scoring batch progress"></progress>
              <p class="scr-caption">
                {{ batch.counts.ready }} scored · {{ batch.counts.failed }} need attention · {{ batch.total }} total
              </p>
              <p
                v-for="item in batch.items.filter((item) => item.status === 'running')"
                :key="item.id"
                class="scr-current-item"
              >
                <strong>{{ item.filename }}</strong>
                <span
                  >{{ stages[item.stage] || item.stage }} · attempt {{ item.attempts }}/{{ batch.max_attempts }}</span
                >
              </p>
              <button class="secondary" :disabled="busy" @click="screen.cancelBatch(batch.id)">Cancel batch</button>
            </article>
          </section>
          <section v-if="batches.some((batch) => batch.counts.failed)" class="panel scr-failed-panel">
            <h2>Needs attention</h2>
            <article v-for="batch in batches.filter((batch) => batch.counts.failed)" :key="batch.id">
              <p class="scr-caption">{{ batch.provider }} / {{ batch.model }} · {{ batch.counts.failed }} failed</p>
              <details>
                <summary>View errors</summary>
                <p
                  v-for="item in batch.items.filter((item) => item.status === 'failed')"
                  :key="item.id"
                  class="scr-caption"
                >
                  {{ item.filename }} — {{ item.error_message }}
                </p>
              </details>
              <button
                class="secondary"
                :disabled="busy || !model || !settingsValid || data.search?.stale || !failedEligible(batch).length"
                @click="retryFailed(batch)"
              >
                Retry failed eligible CVs
              </button>
            </article>
          </section>
        </aside>
      </div>
    </template>
    <p v-if="detailLoading" class="notice" role="status">Loading candidate details…</p>
    <CandidateScoreDetails
      v-if="detail"
      :candidate="detail"
      :job-id="String(route.params.jobId)"
      :busy="contactBusy"
      :error="error"
      @close="screen.closeDetail"
      @save-contact="saveContact"
    />
  </div>
</template>
