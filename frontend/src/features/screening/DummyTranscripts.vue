<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { request } from '../../services/api.js'
const props = defineProps({
  jobId: { type: String, required: true },
  revision: { type: String, default: '' },
})
const scored = ref([]),
  selected = ref([]),
  batches = ref([]),
  providers = ref([]),
  models = ref([])
const settings = ref({
  provider: '',
  model: '',
  timeout_seconds: 120,
  max_attempts: 3,
  questions: 6,
  rounds_per_cv: 1,
  language: 'english',
  follow_ups: true,
})
const loading = ref(false),
  busy = ref(false),
  error = ref(''),
  modelError = ref(''),
  modelsLoading = ref(false),
  search = ref('')
let version = 0,
  modelVersion = 0,
  stopped = false,
  timer
const active = computed(() => batches.value.filter((batch) => ['queued', 'running'].includes(batch.status)))
const reserved = computed(
  () =>
    new Set(
      active.value.flatMap((batch) =>
        batch.items.filter((item) => ['queued', 'running'].includes(item.status)).map((item) => item.cv_id),
      ),
    ),
)
const visible = computed(() =>
  scored.value.filter((cv) =>
    `${cv.contact.name || ''} ${cv.filename}`.toLowerCase().includes(search.value.toLowerCase()),
  ),
)
const total = computed(() => selected.value.length * settings.value.rounds_per_cv)
const valid = computed(
  () =>
    settings.value.model &&
    total.value > 0 &&
    total.value <= 100 &&
    [
      settings.value.questions,
      settings.value.rounds_per_cv,
      settings.value.timeout_seconds,
      settings.value.max_attempts,
    ].every(Number.isInteger) &&
    settings.value.questions >= 2 &&
    settings.value.questions <= 12 &&
    settings.value.rounds_per_cv >= 1 &&
    settings.value.rounds_per_cv <= 3 &&
    settings.value.timeout_seconds >= 5 &&
    settings.value.timeout_seconds <= 600 &&
    settings.value.max_attempts >= 1 &&
    settings.value.max_attempts <= 5,
)
function variation(index) {
  return [
    ['Complete coverage', 'Focused coverage', 'Coverage gaps'][index % 3],
    ['Strong answers', 'Mixed answers', 'Struggles'][Math.floor(index / 3 + index) % 3],
    ['CV claims supported', 'Claims unsubstantiated', 'CV inconsistencies'][
      Math.floor(index / 9 + Math.floor(index / 3) + index) % 3
    ],
  ].join(' / ')
}
function describe(value) {
  return Object.values(value).join(' / ')
}
async function refresh() {
  const current = ++version,
    jobId = props.jobId
  loading.value = true
  error.value = ''
  clearTimeout(timer)
  try {
    const [cvs, history] = await Promise.all([
      request(`/cvs/jobs/${jobId}/dummy-scored`),
      request(`/cvs/jobs/${jobId}/dummy-transcripts`),
    ])
    if (stopped || current !== version || jobId !== props.jobId) return
    scored.value = cvs
    batches.value = history
    selected.value = selected.value.filter(
      (id) => cvs.some((cv) => cv.cv_id === id) && !reserved.value.has(id),
    )
  } catch (exception) {
    if (!stopped && current === version) error.value = exception.message
  } finally {
    if (!stopped && current === version) {
      loading.value = false
      if (active.value.length) timer = setTimeout(refresh, 4000)
    }
  }
}
async function loadModels() {
  const current = ++modelVersion
  models.value = []
  settings.value.model = ''
  modelError.value = ''
  if (!settings.value.provider) return
  modelsLoading.value = true
  try {
    const rows = await request('/ai/models?provider=' + settings.value.provider)
    if (!stopped && current === modelVersion) models.value = rows
  } catch (exception) {
    if (!stopped && current === modelVersion) modelError.value = exception.message
  } finally {
    if (!stopped && current === modelVersion) modelsLoading.value = false
  }
}
async function generate() {
  if (busy.value || loading.value || !valid.value) return
  const jobId = props.jobId
  busy.value = true
  error.value = ''
  try {
    await request(`/cvs/jobs/${jobId}/dummy-transcripts`, {
      method: 'POST',
      body: JSON.stringify({ ...settings.value, cv_ids: [...selected.value] }),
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
    await request(`/cvs/jobs/${jobId}/dummy-transcripts/${batchId}/cancel`, { method: 'POST' })
    if (!stopped && jobId === props.jobId) await refresh()
  } catch (exception) {
    if (!stopped && jobId === props.jobId) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
watch(
  () => [props.jobId, props.revision],
  ([id], previous) => {
    if (id !== previous?.[0]) {
      selected.value = []
      scored.value = []
      batches.value = []
      search.value = ''
    }
    refresh()
  },
  { immediate: true },
)
onMounted(async () => {
  try {
    const rows = await request('/ai/providers')
    if (!stopped) providers.value = rows
  } catch (exception) {
    modelError.value = exception.message
  }
})
onUnmounted(() => {
  stopped = true
  version++
  modelVersion++
  clearTimeout(timer)
})
</script>

<template>
  <section id="synthetic-interviews" class="panel dummy-transcript-tools">
    <div class="compact-heading">
      <div>
        <h2>Generate synthetic interviews</h2>
        <p class="scr-caption">
          LLM-generated test conversations from each scored CV and this job description. Every result is
          labelled synthetic; actual interviews are preserved.
        </p>
      </div>
      <button class="secondary" :disabled="busy || loading" @click="refresh">Refresh generator</button>
    </div>
    <p class="notice">
      Automatic variation mixes complete/focused/missing question coverage, strong/mixed/weak answers and
      supported/unsubstantiated/contradictory CV claims. Larger selections use more combinations, up to 27.
      Generated interviews do not send emails or count as real participation.
    </p>
    <p v-if="error || modelError" class="notice error" role="alert">{{ error || modelError }}</p>
    <div class="generator-settings">
      <label
        >Text AI provider<select v-model="settings.provider" :disabled="busy" @change="loadModels">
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
      ><label
        >Model<select v-model="settings.model" :disabled="busy || modelsLoading">
          <option value="">{{ modelsLoading ? 'Loading models...' : 'Choose text model' }}</option>
          <option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option>
        </select></label
      ><label
        >Seconds per attempt<input
          v-model.number="settings.timeout_seconds"
          type="number"
          min="5"
          max="600"
          :disabled="busy" /></label
      ><label
        >Total attempts<input
          v-model.number="settings.max_attempts"
          type="number"
          min="1"
          max="5"
          :disabled="busy"
      /></label>
    </div>
    <div class="generator-settings">
      <label
        >Questions per interview<input
          id="dummy-questions"
          v-model.number="settings.questions"
          type="number"
          min="2"
          max="12"
          :disabled="busy" /></label
      ><label
        >Rounds per CV<input
          v-model.number="settings.rounds_per_cv"
          type="number"
          min="1"
          max="3"
          :disabled="busy" /></label
      ><label
        >Conversation language<select v-model="settings.language" :disabled="busy">
          <option value="english">English</option>
          <option value="bangla">Bangla</option>
          <option value="mixed">English &amp; Bangla</option>
        </select></label
      ><label class="compact-check"
        ><input v-model="settings.follow_ups" type="checkbox" :disabled="busy" /> Include follow-up
        questions</label
      >
    </div>
    <div class="compact-heading">
      <label
        >Find a scored candidate<input
          v-model="search"
          type="search"
          placeholder="Name or CV filename" /></label
      ><span>{{ selected.length }} CVs / {{ total }} interviews / {{ Math.min(27, total) }} combinations</span
      ><button
        type="button"
        class="text-button"
        :disabled="busy || loading"
        @click="
          selected = visible
            .filter((cv) => !reserved.has(cv.cv_id))
            .slice(0, 50)
            .map((cv) => cv.cv_id)
        "
      >
        Select eligible CVs</button
      ><button type="button" class="text-button" :disabled="busy" @click="selected = []">Clear</button>
    </div>
    <div v-if="visible.length" class="generator-candidates compact-table-wrap">
      <table class="compact-table">
        <thead>
          <tr>
            <th>Select</th>
            <th>Candidate / CV</th>
            <th>CV score</th>
            <th>Preview variation</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="cv in visible" :key="cv.cv_id">
            <td>
              <input
                v-model="selected"
                type="checkbox"
                :value="cv.cv_id"
                :disabled="
                  busy ||
                  loading ||
                  reserved.has(cv.cv_id) ||
                  (selected.length >= 50 && !selected.includes(cv.cv_id))
                "
                :aria-label="'Select ' + cv.filename"
              />
            </td>
            <td>
              {{ cv.contact.name || cv.filename }}<small>{{ cv.filename }}</small>
            </td>
            <td>{{ cv.result.total_score }}</td>
            <td>
              <span v-if="reserved.has(cv.cv_id)">Generation already queued</span
              ><small v-else-if="selected.includes(cv.cv_id)"
                >{{ variation(selected.indexOf(cv.cv_id) * settings.rounds_per_cv)
                }}{{ settings.rounds_per_cv > 1 ? ' + additional variations' : '' }}</small
              ><span v-else>Select to preview</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else class="scr-caption">
      {{
        loading
          ? 'Loading scored candidates...'
          : 'No current scored matching or close CVs. Complete matching and scoring first.'
      }}
    </p>
    <p v-if="total > 100" class="notice error">Choose at most 100 interviews per batch.</p>
    <div class="actions">
      <button :disabled="busy || loading || !valid" @click="generate">
        {{ busy ? 'Queueing...' : 'Generate ' + total + ' synthetic interviews' }}
      </button>
      <p class="scr-caption">
        Saved background batches continue when you leave or sign out. Selected CV content is sent to the
        chosen model.
      </p>
    </div>
    <details v-if="batches.length" open class="generation-history">
      <summary>Generation queue &amp; results</summary>
      <article v-for="batch in batches" :key="batch.id" class="generation-batch">
        <div class="compact-heading">
          <strong>{{ batch.status }} / {{ batch.counts.succeeded }} of {{ batch.total }} saved</strong
          ><small>{{ batch.provider }} / {{ batch.model }}</small
          ><button
            v-if="['queued', 'running'].includes(batch.status)"
            class="secondary"
            :disabled="busy"
            @click="cancel(batch.id)"
          >
            Cancel batch
          </button>
        </div>
        <progress
          :value="batch.total - batch.counts.queued - batch.counts.running"
          :max="Math.max(1, batch.total)"
          aria-label="Synthetic generation progress"
        ></progress>
        <p class="scr-caption">
          {{ batch.counts.queued }} queued / {{ batch.counts.running }} generating /
          {{ batch.counts.failed }} need attention
        </p>
        <details>
          <summary>View conversations &amp; errors</summary>
          <div v-for="item in batch.items" :key="item.id" class="generation-result">
            <div>
              <strong
                >{{ item.filename || 'CV ' + item.cv_id.slice(0, 8) }} / round {{ item.round_number }}</strong
              ><small>{{ describe(item.scenario) }} / {{ item.stage }} / attempt {{ item.attempts }}</small>
              <p v-if="item.error_message" class="text-error">{{ item.error_message }}</p>
            </div>
            <RouterLink v-if="item.interview_id" :to="'/interview-analysis/' + item.interview_id"
              >Open analysis</RouterLink
            ><small v-else-if="item.status === 'succeeded'">Generated session was deleted</small>
          </div>
        </details>
      </article>
    </details>
  </section>
</template>
<style scoped>
.dummy-transcript-tools {
  scroll-margin-top: 24px;
}
.generator-settings {
  display: grid;
  grid-template-columns: repeat(4, minmax(120px, 1fr));
  gap: 12px;
  margin: 12px 0;
}
.generator-candidates {
  max-height: 45vh;
  overflow: auto;
  margin: 12px 0;
}
.generator-settings input[type='checkbox'] {
  width: auto;
}
.generation-history {
  margin-top: 16px;
  max-height: 65vh;
  overflow: auto;
}
.generation-batch {
  padding: 12px;
  margin-top: 10px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
.generation-batch progress {
  width: 100%;
}
.generation-result {
  display: flex;
  gap: 12px;
  justify-content: space-between;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid #e2e8f0;
}
.generation-result small {
  display: block;
  color: #64748b;
}
@media (max-width: 750px) {
  .generator-settings {
    grid-template-columns: repeat(2, 1fr);
  }
}
</style>
