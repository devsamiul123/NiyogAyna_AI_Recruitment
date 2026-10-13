<script setup>
import { onUnmounted, ref, watch } from 'vue'
import { request } from '../../services/api.js'

const props = defineProps({ jobId: { type: String, required: true }, revision: { type: String, default: '' } })
const scored = ref([])
const selected = ref([])
const results = ref([])
const questions = ref(6)
const loading = ref(false)
const busy = ref(false)
const error = ref('')
let version = 0
let stopped = false

async function loadScored() {
  const current = ++version
  loading.value = true
  error.value = ''
  selected.value = []
  scored.value = []
  try {
    const data = await request('/cvs/jobs/' + props.jobId + '/dummy-scored')
    if (!stopped && current === version) scored.value = data
  } catch (exception) {
    if (!stopped && current === version) error.value = exception.message
  } finally {
    if (!stopped && current === version) loading.value = false
  }
}
async function generate() {
  if (busy.value || loading.value || !selected.value.length || !Number.isInteger(questions.value) || questions.value < 2 || questions.value > 12) return
  const id = props.jobId
  busy.value = true
  error.value = ''
  try {
    const data = await request('/cvs/jobs/' + id + '/dummy-transcripts', {
      method: 'POST', body: JSON.stringify({ cv_ids: [...selected.value], questions: questions.value }),
    })
    if (!stopped && id === props.jobId) {
      results.value = data.interviews
      selected.value = []
    }
  } catch (exception) {
    if (!stopped && id === props.jobId) error.value = exception.message
  } finally {
    if (!stopped) busy.value = false
  }
}
watch(() => [props.jobId, props.revision], ([id], previous) => {
  if (id !== previous?.[0]) results.value = []
  loadScored()
}, { immediate: true })
onUnmounted(() => { stopped = true; version++ })
</script>
<template>
  <details class="panel dummy-transcript-tools">
    <summary>Test tools: Generate dummy interview transcripts</summary>
    <p class="scr-caption">For current scored matching/close dummy applications only. Creates labelled template interviews for testing, without audio or an AI call.</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="loading" class="scr-caption" role="status">Loading scored dummy applications...</p>
    <div class="compact-heading">
      <div>
        <label for="dummy-questions">Questions per interview</label>
        <input id="dummy-questions" v-model.number="questions" type="number" min="2" max="12" :disabled="busy" />
      </div>
      <button class="secondary" :disabled="busy || loading" @click="loadScored">Refresh scored CVs</button>
      <button :disabled="busy || loading || !selected.length || !Number.isInteger(questions) || questions < 2 || questions > 12" @click="generate">
        {{ busy ? 'Creating...' : 'Generate selected transcripts' }}
      </button>
    </div>
    <div v-if="scored.length" class="compact-table-wrap">
      <table class="compact-table">
        <thead><tr><th>Select</th><th>Candidate / CV</th><th>CV score</th></tr></thead>
        <tbody>
          <tr v-for="cv in scored" :key="cv.cv_id">
            <td><input v-model="selected" type="checkbox" :value="cv.cv_id" :disabled="busy || loading || (selected.length >= 50 && !selected.includes(cv.cv_id))" :aria-label="'Select ' + cv.filename" /></td>
            <td>{{ cv.contact.name || cv.filename }}</td>
            <td>{{ cv.result.total_score }}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p v-else-if="!loading" class="scr-caption">No eligible scored dummy applications yet.</p>
    <div v-for="interview in results" :key="interview.id" class="compact-heading" role="status">
      <span>{{ interview.existing ? 'Existing dummy interview' : 'Dummy interview created' }}</span>
      <RouterLink :to="'/interview-analysis/' + interview.id">Open analysis</RouterLink>
    </div>
  </details>
</template>
