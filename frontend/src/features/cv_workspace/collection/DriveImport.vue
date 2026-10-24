<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { request } from '../../../shared/services/api'
const props = defineProps({ jobId: { type: String, required: true } })
const emit = defineEmits(['imported'])
const folder = ref('')
const state = ref(null)
const busy = ref(false)
const error = ref('')
const active = computed(() => ['queued', 'running'].includes(state.value?.status))
const prefix = '/cv-workspace/jobs/' + props.jobId + '/drive'
let stopped = false
let timer

async function load(initial = false) {
  try {
    const saved = await request(prefix)
    if (stopped) return
    const finished = active.value && !['queued', 'running'].includes(saved.status)
    state.value = saved
    error.value = ''
    if (initial) folder.value = saved.folder_id || ''
    if (finished) emit('imported')
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    if (!stopped && (active.value || error.value)) timer = setTimeout(load, 3000)
  }
}
async function importFiles() {
  if (busy.value || active.value || !folder.value.trim()) return
  busy.value = true
  error.value = ''
  try {
    const saved = await request(prefix, { method: 'POST', body: JSON.stringify(state.value?.form ? {} : { folder: folder.value }) })
    if (stopped) return
    state.value = saved
    clearTimeout(timer)
    timer = setTimeout(load, 1000)
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally { busy.value = false }
}
onMounted(() => load(true))
onUnmounted(() => { stopped = true; clearTimeout(timer) })
</script>

<template>
  <section class="panel cv-drive-panel">
    <div class="model-heading"><h2>Import from Google Drive</h2><span v-if="active" class="pill" role="status">{{ state.status }}</span></div>
    <p class="muted field-help">Check a folder for new PDF and DOCX CVs, including uploads from a Google Form. Imported CVs join this job’s collection, ready for extraction.</p>
    <p v-if="state && !state.configured" class="notice">Configure Google Drive credentials in the server .env file, then recreate the backend and worker. See README → Google Drive CV import.</p>
    <form @submit.prevent="importFiles">
      <p v-if="state?.form" class="notice">Google Form CV collection is connected. Check below to import new submissions.</p>
      <template v-else>
        <label :for="'drive-folder-' + jobId">Drive folder link or ID</label>
        <input :id="'drive-folder-' + jobId" v-model="folder" required maxlength="500" placeholder="https://drive.google.com/drive/folders/…" :disabled="busy || active" />
      </template>
      <p class="muted field-help">Checks files directly inside this folder. Up to 50 files / 100 MB per check, 10 MB per CV. Previously imported files and identical CVs are skipped.</p>
      <button :disabled="busy || active || !state?.configured || !folder.trim()">{{ active ? 'Import in progress…' : busy ? 'Queuing…' : 'Check and import new CVs' }}</button>
    </form>
    <p v-if="error || state?.error_message" class="notice error" role="alert">{{ error || state.error_message }}</p>
    <p v-if="state?.checked_at" class="muted field-help">Last check: {{ new Date(state.checked_at).toLocaleString() }}</p>
    <template v-if="state?.result">
      <p role="status">{{ state.result.stored }} imported · {{ state.result.duplicates }} duplicates · {{ state.result.known }} already checked · {{ state.result.rejected }} rejected</p>
      <p v-if="state.result.more_available" class="notice">More files may be available. Check again to continue importing.</p>
      <details v-if="state.result.files?.length"><summary>Import details</summary>
        <ul class="cv-drive-results"><li v-for="(file, index) in state.result.files" :key="index"><strong>{{ file.filename }}</strong> — {{ file.message || file.status }}</li></ul>
      </details>
    </template>
  </section>
</template>
