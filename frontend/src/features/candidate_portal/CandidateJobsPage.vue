<script setup>
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { request } from '../../shared/services/api'
import JobDocument from '../jobs/JobDocument.vue'
const route = useRoute()
const router = useRouter()
const jobs = ref([])
const selected = ref(null)
const error = ref('')
const loading = ref(true)
const busy = ref(false)
const hasMore = ref(false)
let stopped = false
let sequence = 0

async function load() {
  const current = ++sequence
  loading.value = true
  selected.value = null
  error.value = ''
  try {
    if (route.params.jobId) {
      const result = await request('/candidate/jobs/' + route.params.jobId)
      if (!stopped && current === sequence) selected.value = result
    } else {
      const result = await request('/candidate/jobs?limit=50')
      if (!stopped && current === sequence) { jobs.value = result; hasMore.value = result.length === 50 }
    }
  } catch (exception) {
    if (!stopped && current === sequence) error.value = exception.message
  } finally { if (!stopped && current === sequence) loading.value = false }
}
async function more() {
  if (busy.value) return
  busy.value = true
  const current = sequence
  try {
    const values = await request('/candidate/jobs?limit=50&offset=' + jobs.value.length)
    if (!stopped && current === sequence) { jobs.value.push(...values); hasMore.value = values.length === 50 }
  } catch (exception) { if (!stopped && current === sequence) error.value = exception.message }
  finally { busy.value = false }
}
async function apply() {
  if (busy.value || !selected.value) return
  busy.value = true
  error.value = ''
  try {
    const application = await request('/candidate/jobs/' + selected.value.id + '/apply', { method: 'POST' })
    if (!stopped) await router.push('/candidate/applications/' + application.id)
  } catch (exception) { if (!stopped) error.value = exception.message }
  finally { busy.value = false }
}
watch(() => route.params.jobId, load)
onMounted(load)
onUnmounted(() => { stopped = true; sequence++ })
</script>
<template>
  <header class="page-header"><RouterLink v-if="route.params.jobId" to="/candidate/jobs" class="jobs-back">← Back to open jobs</RouterLink><p class="eyebrow">CANDIDATE OPPORTUNITIES</p><h1>{{ selected?.title || 'Open jobs' }}</h1><p class="muted">Choose a role, review the description and apply with your PDF or DOCX CV.</p></header>
  <p v-if="loading" class="notice" role="status">Loading jobs…</p>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <section v-if="selected" class="panel jd-paper"><JobDocument :text="selected.description" /><div class="actions"><button :disabled="busy" @click="apply">{{ busy ? 'Opening application…' : selected.application ? 'Continue application' : 'Apply for this job' }}</button><RouterLink to="/candidate/applications" class="button secondary">My applications</RouterLink></div></section>
  <template v-else-if="!route.params.jobId && !loading">
    <p v-if="route.query.job" class="notice">You followed a job link. Its role is highlighted below when available. <RouterLink :to="'/candidate/jobs/' + route.query.job">Check linked job</RouterLink></p>
    <p v-if="!jobs.length" class="panel empty">No jobs are accepting applications right now.</p>
    <div class="jobs-card-list"><article v-for="job in jobs" :key="job.id" class="job-card" :class="{ 'linked-job': job.id === route.query.job }"><div><h2><RouterLink :to="'/candidate/jobs/' + job.id">{{ job.title }}</RouterLink></h2><p class="muted field-help">Open for applications · Posted {{ new Date(job.created_at).toLocaleDateString() }}</p></div><RouterLink :to="'/candidate/jobs/' + job.id" class="button secondary">View job</RouterLink></article></div>
    <button v-if="hasMore" class="secondary" :disabled="busy" @click="more">Load more jobs</button>
  </template>
</template>
