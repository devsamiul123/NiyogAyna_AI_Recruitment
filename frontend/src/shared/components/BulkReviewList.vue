<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { request } from '../services/api.js'
const props = defineProps({
  jobId: String,
  kind: String,
  settings: Object,
  canProcess: { type: Boolean, default: true },
})
const emit = defineEmits(['view', 'updated'])
const filter = ref('not_analyzed'),
  search = ref(''),
  rows = ref([]),
  counts = ref({}),
  selected = ref([])
const batches = ref([]),
  offset = ref(0),
  total = ref(0),
  busy = ref(false),
  loading = ref(false),
  error = ref('')
let version = 0,
  stopped = false,
  timer,
  searchTimer
const eligible = computed(() => rows.value.filter((row) => row.selectable))
const active = computed(() =>
  batches.value.filter((row) => row.kind === props.kind && ['queued', 'running'].includes(row.status)),
)
const visibleBatches = computed(() => [
  ...active.value,
  ...batches.value
    .filter((row) => row.kind === props.kind && !['queued', 'running'].includes(row.status))
    .slice(0, 3),
])
const statusLabel = (value) =>
  ({
    analyzed: 'Analyzed',
    not_analyzed: 'Not analyzed',
    processing: 'Processing',
    attention: 'Needs attention',
  })[value]
async function refresh() {
  const requestVersion = ++version
  if (!props.jobId) {
    rows.value = []
    batches.value = []
    loading.value = false
    total.value = 0
    return
  }
  loading.value = true
  error.value = ''
  try {
    const [list, history] = await Promise.all([
      request(
        `/analysis-reports/jobs/${props.jobId}/reviews/${props.kind}?status=${filter.value}&search=${encodeURIComponent(search.value)}&offset=${offset.value}`,
      ),
      request(`/analysis-reports/jobs/${props.jobId}/batches`),
    ])
    if (stopped || requestVersion !== version) return
    rows.value = list.entries
    total.value = list.total
    counts.value = list.counts
    batches.value = history
    selected.value = selected.value.filter((id) => rows.value.some((row) => row.id === id && row.selectable))
  } catch (exception) {
    if (!stopped && requestVersion === version) error.value = exception.message
  } finally {
    if (!stopped && requestVersion === version) loading.value = false
  }
}
async function process(ids) {
  if (busy.value || !props.canProcess || !ids.length) return
  const targetJob = props.jobId,
    targetKind = props.kind
  busy.value = true
  error.value = ''
  try {
    await request(`/analysis-reports/jobs/${targetJob}/reviews/${targetKind}`, {
      method: 'POST',
      body: JSON.stringify({
        interview_ids: ids,
        settings: targetKind === 'assessment' ? null : props.settings,
      }),
    })
    if (stopped || targetJob !== props.jobId || targetKind !== props.kind) return
    selected.value = []
    await refresh()
    emit('updated')
  } catch (exception) {
    if (!stopped && targetJob === props.jobId && targetKind === props.kind) error.value = exception.message
  } finally {
    busy.value = false
  }
}
async function cancel(id) {
  if (busy.value) return
  const targetJob = props.jobId,
    targetKind = props.kind
  busy.value = true
  try {
    await request(`/analysis-reports/batches/${id}/cancel`, { method: 'POST' })
    if (stopped || targetJob !== props.jobId || targetKind !== props.kind) return
    await refresh()
    emit('updated')
  } catch (exception) {
    if (!stopped && targetJob === props.jobId && targetKind === props.kind) error.value = exception.message
  } finally {
    busy.value = false
  }
}
watch(
  [() => props.jobId, () => props.kind],
  () => {
    selected.value = []
    offset.value = 0
    filter.value = 'not_analyzed'
    search.value = ''
    rows.value = []
    counts.value = {}
    batches.value = []
    refresh()
  },
  { immediate: true },
)
watch(filter, () => {
  selected.value = []
  offset.value = 0
  refresh()
})
watch(search, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    offset.value = 0
    selected.value = []
    refresh()
  }, 250)
})
watch(offset, refresh)
timer = setInterval(async () => {
  if (!busy.value && active.value.length) {
    await refresh()
    emit('updated')
  }
}, 4000)
onUnmounted(() => {
  stopped = true
  version++
  clearInterval(timer)
  clearTimeout(searchTimer)
})
defineExpose({ refresh })
</script>

<template>
  <section v-if="jobId" class="panel bulk-review">
    <div class="review-toolbar">
      <div>
        <h2>{{ kind === 'assessment' ? 'Assessments & reports' : 'Completed interviews' }}</h2>
        <p class="muted">
          {{ counts.not_analyzed || 0 }} not analyzed · {{ counts.analyzed || 0 }} analyzed ·
          {{ counts.attention || 0 }} need attention
        </p>
      </div>
      <button class="secondary" type="button" :disabled="busy || loading" @click="refresh">
        Refresh list
      </button>
    </div>
    <div class="review-toolbar">
      <label>Find candidate<input v-model="search" type="search" placeholder="Search by name" /></label
      ><label
        >Show<select v-model="filter">
          <option value="not_analyzed">Not analyzed</option>
          <option value="all">All candidates</option>
          <option value="analyzed">Analyzed</option>
          <option value="attention">Needs attention</option>
        </select></label
      ><button
        type="button"
        class="text-button"
        :disabled="busy || !eligible.length"
        @click="selected = eligible.map((row) => row.id)"
      >
        Select eligible on this page</button
      ><button type="button" class="text-button" :disabled="busy" @click="selected = []">Clear</button>
    </div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading && !rows.length" class="muted" role="status">Loading interviews...</p>
    <p v-else-if="!rows.length" class="muted">No interviews in this view.</p>
    <div class="review-rows">
      <div v-for="row in rows" :key="row.id" class="review-row">
        <input
          v-if="row.status !== 'analyzed' && row.status !== 'processing'"
          v-model="selected"
          type="checkbox"
          :value="row.id"
          :disabled="busy || !row.selectable"
          :aria-label="'Select ' + row.name"
        /><span v-else class="checkbox-space"></span>
        <div>
          <strong>{{ row.name }}</strong
          ><small
            >{{ new Date(row.scheduled_at).toLocaleString()
            }}{{ row.synthetic ? ' · Dummy round' : '' }}</small
          >
        </div>
        <div>
          <span class="pill">{{ statusLabel(row.status) }}</span>
          <details v-if="row.message" class="review-message">
            <summary>Details</summary>
            <small>{{ row.message }}</small>
          </details>
        </div>
        <div class="actions">
          <button type="button" class="secondary" :disabled="busy" @click="emit('view', row.id)">View</button
          ><button
            v-if="row.selectable"
            type="button"
            :disabled="busy || !canProcess"
            @click="process([row.id])"
          >
            {{ row.status === 'attention' ? 'Retry' : 'Process' }}
          </button>
        </div>
      </div>
    </div>
    <div class="review-toolbar">
      <button type="button" :disabled="busy || !canProcess || !selected.length" @click="process(selected)">
        {{ busy ? 'Saving...' : 'Process selected (' + selected.length + ')' }}
      </button>
      <p class="muted">Runs in the background. Current completed results are excluded.</p>
      <div class="actions" v-if="total > 50">
        <button type="button" class="secondary" :disabled="!offset || loading" @click="offset -= 50">
          Previous</button
        ><span>{{ offset + 1 }}–{{ Math.min(offset + 50, total) }} / {{ total }}</span
        ><button
          type="button"
          class="secondary"
          :disabled="offset + 50 >= total || loading"
          @click="offset += 50"
        >
          Next
        </button>
      </div>
    </div>
    <div v-for="batch in visibleBatches" :key="batch.id" class="review-batch">
      <div class="review-toolbar">
        <strong>{{ batch.status }} · {{ batch.counts.succeeded }}/{{ batch.total }} saved</strong
        ><span
          >{{ batch.counts.queued }} queued · {{ batch.counts.running }} running ·
          {{ batch.counts.failed }} need attention</span
        ><button
          v-if="['queued', 'running'].includes(batch.status)"
          type="button"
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
        aria-label="Review batch progress"
      ></progress>
      <details v-if="batch.items.some((item) => item.error_message)" class="review-message">
        <summary>View issues ({{ batch.items.filter((item) => item.error_message).length }})</summary>
        <div class="review-issues">
          <p
            v-for="item in batch.items.filter((item) => item.error_message)"
            :key="item.interview_id"
            class="muted"
          >
            {{ item.error_message }}
          </p>
        </div>
      </details>
    </div>
  </section>
</template>

<style scoped>
.bulk-review {
  display: grid;
  gap: 12px;
}
.review-toolbar {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
}
.review-toolbar label {
  min-width: 180px;
}
.review-toolbar h2,
.review-toolbar p {
  margin: 0;
}
.review-rows {
  max-height: 65vh;
  overflow: auto;
}
.review-row {
  display: grid;
  grid-template-columns: 20px minmax(150px, 1fr) minmax(180px, 1.4fr) auto;
  gap: 12px;
  align-items: center;
  border-bottom: 1px solid #e2e8f0;
  padding: 10px 0;
}
.review-row input {
  width: auto;
}
.review-row small {
  display: block;
  color: #64748b;
  margin-top: 3px;
}
.review-row .actions {
  margin: 0;
}
.review-batch {
  padding: 12px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}
.review-batch progress {
  width: 100%;
  margin-top: 8px;
}
.review-message {
  margin-top: 4px;
  font-size: 13px;
}
.review-message summary {
  cursor: pointer;
  color: #475569;
}
.review-issues {
  max-height: 30vh;
  overflow: auto;
  overflow-wrap: anywhere;
}
@media (max-width: 700px) {
  .review-row {
    grid-template-columns: 20px 1fr;
  }
  .review-row .actions {
    grid-column: 2;
  }
}
</style>
