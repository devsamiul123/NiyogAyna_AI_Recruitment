<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { listRecords, request } from '../../../shared/services/api'
import RequestState from '../../../shared/components/RequestState.vue'

const documents = ref([])
const fileInput = ref(null)
const selectedFile = ref(null)
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const message = ref('')
const removing = ref(null)
const query = ref('')
const sources = ref([])
const searched = ref(false)
const searchBusy = ref(false)
const searchError = ref('')
const scope = ref('')
let timer
let disposed = false
const processing = computed(() => documents.value.some(item => ['queued', 'running'].includes(item.status)))
const ready = computed(() => documents.value.filter(item => item.status === 'ready'))

async function load(initial = false) {
  clearTimeout(timer)
  if (initial) loading.value = true
  try {
    const records = await listRecords('admin/documents')
    if (disposed) return
    documents.value = records
    const readyIds = new Set(records.filter(item => item.status === 'ready').map(item => item.id))
    sources.value = sources.value.filter(source => readyIds.has(source.document_id))
    if (scope.value && !readyIds.has(scope.value)) scope.value = ''
    error.value = ''
    if (processing.value) timer = setTimeout(() => load(), 2000)
  } catch (exception) {
    if (!disposed) {
      error.value = exception.message
      timer = setTimeout(() => load(), 5000)
    }
  } finally {
    if (!disposed) loading.value = false
  }
}

function selectFile(event) {
  selectedFile.value = event.target.files[0] || null
  error.value = ''
}

async function upload() {
  if (busy.value || !selectedFile.value) return
  const file = selectedFile.value
  if (!/\.(pdf|docx)$/i.test(file.name) || !file.size || file.size > 10 * 1024 * 1024) {
    error.value = 'Choose a non-empty PDF or DOCX file up to 10 MB.'
    return
  }
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const body = new FormData()
    body.append('file', file)
    await request('/admin/documents', { method: 'POST', body })
    selectedFile.value = null
    fileInput.value.value = ''
    message.value = 'Document uploaded. Processing will continue in the background.'
    await load()
  } catch (exception) {
    error.value = exception.message
  } finally {
    busy.value = false
  }
}

async function retry(document) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await request('/admin/documents/' + document.id + '/retry', { method: 'POST' })
    await load()
  } catch (exception) {
    error.value = exception.message
  } finally {
    busy.value = false
  }
}

async function remove() {
  if (busy.value || !removing.value) return
  busy.value = true
  error.value = ''
  message.value = ''
  try {
    const id = removing.value.id
    await request('/admin/documents/' + id, { method: 'DELETE' })
    sources.value = sources.value.filter(source => source.document_id !== id)
    if (scope.value === id) scope.value = ''
    removing.value = null
    message.value = 'Document, stored file and indexed text deleted.'
    await load()
  } catch (exception) {
    await load()
    error.value = exception.message
  } finally {
    busy.value = false
  }
}

async function search() {
  if (searchBusy.value || !query.value.trim()) return
  searchBusy.value = true
  searchError.value = ''
  sources.value = []
  try {
    sources.value = await request('/admin/documents/retrieve', {
      method: 'POST', body: JSON.stringify({ query: query.value.trim(), document_ids: scope.value ? [scope.value] : null, limit: 5 }),
    })
    searched.value = true
  } catch (exception) {
    searchError.value = exception.message
  } finally {
    searchBusy.value = false
  }
}

onMounted(() => load(true))
onUnmounted(() => { disposed = true; clearTimeout(timer) })
</script>

<template>
  <header class="page-header"><p class="eyebrow">ADMINISTRATION</p><h1>Company documents</h1><p class="muted">Manage the company knowledge used by recruitment workflows.</p></header>
  <p v-if="message" class="notice" role="status">{{ message }}</p>
  <RequestState :loading="loading" :error="error" @retry="load(true)" />
  <section v-if="removing" class="notice" role="alert">
    <p>Delete <strong>{{ removing.filename }}</strong> and its stored file and indexed text? This cannot be undone.</p>
    <div class="actions"><button class="danger" :disabled="busy" @click="remove">Confirm deletion</button><button class="secondary" :disabled="busy" @click="removing = null">Cancel</button></div>
  </section>
  <section class="panel document-upload">
    <form class="upload-row" @submit.prevent="upload">
      <div><label for="company-file">Upload company document</label><input id="company-file" ref="fileInput" type="file" accept=".pdf,.docx" :disabled="busy" @change="selectFile"><p class="muted file-help">PDF or DOCX · Up to 10 MB · Text documents only</p></div>
      <button :disabled="busy || !selectedFile">{{ busy ? 'Please wait…' : 'Upload document' }}</button>
    </form>
  </section>
  <section class="panel document-library">
    <div class="model-heading"><h2>Document library <span class="count">{{ documents.length }}</span></h2><button class="secondary" :disabled="loading" @click="load(true)">Refresh</button></div>
    <p v-if="processing" class="muted" role="status">Processing documents. Status updates automatically.</p>
    <p v-if="!loading && !documents.length" class="empty">No company documents. Upload a company overview or policy to get started.</p>
    <div v-if="documents.length" class="table-scroll">
      <table class="data-table"><thead><tr><th>Document</th><th>Size</th><th>Status</th><th>Indexed text</th><th class="table-actions">Actions</th></tr></thead>
        <tbody><tr v-for="document in documents" :key="document.id">
          <td><strong>{{ document.filename }}</strong><small>{{ new Date(document.created_at).toLocaleDateString() }} · {{ document.file_type.toUpperCase() }}</small></td>
          <td>{{ (document.size_bytes / 1024).toFixed(1) }} KB</td>
          <td><span class="pill" :class="'document-' + document.status">{{ document.status }}</span><progress v-if="['queued', 'running'].includes(document.status)" :value="document.progress" max="100" :aria-label="document.filename + ' processing progress'"></progress><small v-if="document.error_message" class="text-error">{{ document.error_message }}</small></td>
          <td>{{ document.chunk_count }} chunks</td>
          <td><div class="actions"><button v-if="document.status === 'failed'" class="secondary" :disabled="busy" @click="retry(document)">Retry</button><button class="danger" :disabled="busy" @click="removing = document">{{ document.status === 'deleting' ? 'Retry cleanup' : 'Delete' }}</button></div></td>
        </tr></tbody>
      </table>
    </div>
  </section>
  <section class="panel retrieval-panel">
    <h2>Search company knowledge</h2>
    <form class="search-row" @submit.prevent="search">
      <div><label for="knowledge-query">Search terms</label><input id="knowledge-query" v-model="query" maxlength="500" required placeholder="e.g. company services or employee benefits"></div>
      <div><label for="knowledge-scope">Documents</label><select id="knowledge-scope" v-model="scope"><option value="">All ready documents</option><option v-for="document in ready" :key="document.id" :value="document.id">{{ document.filename }}</option></select></div>
      <button :disabled="searchBusy || !ready.length">{{ searchBusy ? 'Searching…' : 'Search' }}</button>
    </form>
    <p v-if="searchError" class="notice error" role="alert">{{ searchError }}</p>
    <p v-if="searched && !sources.length" class="empty" role="status">No matching text found. Try other terms or documents.</p>
    <article v-for="source in sources" :key="source.chunk_id" class="record"><h3>{{ source.filename }} <span class="pill">{{ source.location }} · Chunk {{ source.position }}</span></h3><p>{{ source.text }}</p></article>
  </section>
</template>
