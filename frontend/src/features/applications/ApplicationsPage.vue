<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { request } from '../../services/api'
const route = useRoute()
const applications = ref([])
const selected = ref(null)
const file = ref(null)
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const hasMore = ref(false)
let timer
let stopped = false
let sequence = 0
let refreshing = false
function label(status) { return ({ awaiting_cv: 'Attach your CV', processing_cv: 'Processing CV', cv_failed: 'CV processing failed', submitted: 'Submitted', queued: 'Queued', running: 'Processing', ready: 'Ready', failed: 'Failed' })[status] || status }
async function load(poll = false) {
  if (refreshing && poll) return
  const current = ++sequence
  refreshing = true
  if (!poll) { loading.value = true; selected.value = null; error.value = ''; file.value = null }
  try {
    const path = route.params.applicationId ? '/candidate/applications/' + route.params.applicationId : '/candidate/applications?limit=50'
    const value = await request(path)
    if (stopped || current !== sequence) return
    if (route.params.applicationId) selected.value = value
    else { applications.value = value; hasMore.value = value.length === 50 }
  } catch (exception) { if (!stopped && current === sequence) error.value = exception.message }
  finally { if (!stopped && current === sequence) { loading.value = false; refreshing = false } }
}
async function more() {
  if (busy.value) return
  busy.value = true
  const current = sequence
  try {
    const values = await request('/candidate/applications?limit=50&offset=' + applications.value.length)
    if (!stopped && current === sequence) { applications.value.push(...values); hasMore.value = values.length === 50 }
  } catch (exception) { if (!stopped && current === sequence) error.value = exception.message }
  finally { busy.value = false }
}
async function upload(retry = false) {
  if (busy.value || !selected.value) return
  if (!retry && (!file.value || file.value.size > 10 * 1024 * 1024 || !file.value.name.toLowerCase().endsWith('.pdf'))) { error.value = 'Choose a PDF CV up to 10 MB.'; return }
  busy.value = true
  error.value = ''
  const current = sequence
  const id = selected.value.id
  try {
    const data = new FormData()
    if (!retry) data.append('file', file.value)
    await request('/candidate/applications/' + id + '/cv' + (retry ? '/retry' : ''), { method: 'POST', ...(retry ? {} : { body: data }) })
    if (!stopped && current === sequence) await load(true)
  } catch (exception) { if (!stopped && current === sequence) error.value = exception.message }
  finally { busy.value = false }
}
watch(() => route.params.applicationId, () => load())
onMounted(async () => { await load(); if (!stopped) timer = setInterval(() => { if (!busy.value && selected.value && ['queued', 'running'].includes(selected.value.cv?.status)) load(true) }, 2000) })
onUnmounted(() => { stopped = true; sequence++; clearInterval(timer) })
</script>
<template>
  <header class="page-header"><RouterLink v-if="route.params.applicationId" to="/candidate/applications" class="jobs-back">← Back to my applications</RouterLink><p class="eyebrow">MY APPLICATIONS</p><h1>{{ selected?.job_title || 'Your applications' }}</h1><p class="muted">Attach your CV and follow your submission status.</p></header>
  <p v-if="loading" class="notice" role="status">Loading applications…</p><p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <section v-if="selected" class="panel application-panel">
    <div class="model-heading"><h2>{{ label(selected.status) }}</h2><span class="pill">Job {{ selected.intake_status }}</span></div>
    <p class="muted field-help">Started {{ new Date(selected.created_at).toLocaleString() }} · Job version {{ selected.job_version }}</p>
    <p v-if="selected.submitted_at" class="notice" role="status">Your application was submitted on {{ new Date(selected.submitted_at).toLocaleString() }}.</p>
    <template v-if="selected.cv">
      <h3>{{ selected.cv.filename }}</h3><p role="status">{{ label(selected.cv.status) }} · {{ selected.cv.progress }}%</p>
      <progress :value="selected.cv.progress" max="100" aria-label="CV processing progress"></progress>
      <p v-if="selected.cv.error_message" class="notice error">{{ selected.cv.error_message }}</p>
      <div class="actions"><a :href="'/api/v1/candidate/applications/' + selected.id + '/cv'" class="button secondary">Download my CV</a><button v-if="selected.cv.status === 'failed'" :disabled="busy || selected.cv.attempts >= 3" @click="upload(true)">Retry processing</button></div>
    </template>
    <form v-else-if="selected.intake_status === 'open'" @submit.prevent="upload()">
      <p>Your application is not submitted until a readable CV has been attached and processed.</p>
      <label for="application-cv">PDF CV</label><input id="application-cv" type="file" accept=".pdf,application/pdf" :disabled="busy" @change="file = $event.target.files?.[0] || null">
      <p class="muted field-help">One PDF, up to 10 MB. Your CV is private to this application and its interviewer.</p>
      <button :disabled="busy || !file">{{ busy ? 'Uploading…' : 'Attach CV and submit' }}</button>
    </form>
    <p v-else class="notice">This job is no longer accepting CVs. Browse other open jobs.</p>
    <RouterLink to="/candidate/jobs" class="jobs-back">Browse open jobs</RouterLink>
  </section>
  <template v-else-if="!route.params.applicationId && !loading">
    <p v-if="!applications.length" class="panel empty">No applications yet. <RouterLink to="/candidate/jobs">Browse open jobs</RouterLink></p>
    <div class="jobs-card-list"><article v-for="application in applications" :key="application.id" class="job-card"><div><h2>{{ application.job_title }}</h2><span class="pill">{{ label(application.status) }}</span><p class="muted field-help">{{ new Date(application.created_at).toLocaleString() }} · Job {{ application.intake_status }}</p></div><RouterLink :to="'/candidate/applications/' + application.id" class="button secondary">View application</RouterLink></article></div>
    <button v-if="hasMore" class="secondary" :disabled="busy" @click="more">Load more applications</button>
  </template>
</template>
