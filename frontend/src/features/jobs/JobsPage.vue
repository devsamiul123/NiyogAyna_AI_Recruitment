<script setup>
import { computed, onMounted, onUnmounted, reactive, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RequestState from '../../components/RequestState.vue'
import JobDetail from './JobDetail.vue'
import { useJobWorkspace } from '../../composables/useJobWorkspace'
import { statusLabel } from '../ai/status'

const route = useRoute()
const router = useRouter()
const { providers, models, documents, jobs, selected, events, workerStatus, loading, detailLoading, modelsLoading, saving, error, modelError, connectionError, chooseProvider, selectJob, load, submit, retryJob, stop } = useJobWorkspace()
const form = reactive({ title: '', requirements: '', provider: '', model: '', document_ids: [] })
const detailId = computed(() => route.params.jobId || '')
const selectedProvider = computed(() => providers.value.find(provider => provider.id === form.provider))
watch(() => form.provider, async provider => {
  form.model = ''
  if (provider) await chooseProvider(provider)
})
watch(models, items => {
  if (!items.some(item => item.id === form.model)) form.model = items[0]?.id || ''
})
watch(detailId, id => selectJob(id))
async function initialize() {
  await load()
  if (!form.provider) form.provider = providers.value.find(provider => provider.configured)?.id || ''
  if (detailId.value) await selectJob(detailId.value)
}
async function create() {
  const job = await submit({ ...form, document_ids: form.document_ids.length ? [...form.document_ids] : null })
  if (job) {
    form.title = ''
    form.requirements = ''
    await router.push('/jobs/' + job.id)
  }
}
onMounted(initialize)
onUnmounted(stop)
</script>

<template>
  <header class="page-header job-page-heading"><RouterLink v-if="detailId" to="/jobs" class="job-back-arrow" aria-label="Back to jobs" title="Back to jobs"><svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M19 12H5m7-7-7 7 7 7" /></svg></RouterLink><div><p class="eyebrow">RECRUITMENT</p><h1>Jobs</h1><p class="muted">Create structured job drafts from role requirements and company knowledge.</p></div></header>
  <RequestState :loading="loading" :error="error" @retry="initialize" />
  <p v-if="connectionError" class="notice error" role="status">{{ connectionError }} · Reconnecting automatically.</p>
  <p v-if="workerStatus && !workerStatus.online" class="notice" role="status">Processing is unavailable. Queued drafts will start when the worker reconnects.</p>
  <div class="job-workspace" :class="{ 'job-workspace-detail': detailId }">
    <section v-if="!detailId" class="panel">
      <h2>Create a job description</h2>
      <form @submit.prevent="create"><fieldset :disabled="saving || loading">
        <label for="job-title">Job title</label><input id="job-title" v-model="form.title" required maxlength="200" placeholder="Frontend Developer">
        <label for="job-requirements">Role requirements</label><textarea id="job-requirements" v-model="form.requirements" required maxlength="10000" rows="5" placeholder="Responsibilities, required/preferred skills, experience, qualifications and any confirmed job details"></textarea>
        <label for="job-documents">Company documents</label><select id="job-documents" v-model="form.document_ids" multiple size="3"><option v-for="document in documents" :key="document.id" :value="document.id">{{ document.filename }}</option></select><p class="muted field-help">Leave unselected to search all ready company documents.</p>
        <p v-if="!documents.length" class="notice">Ask an administrator to upload and process company documents before creating a draft.</p>
        <label for="job-provider">Provider</label><select id="job-provider" v-model="form.provider" required><option disabled value="">Choose provider</option><option v-for="provider in providers" :key="provider.id" :value="provider.id" :disabled="!provider.configured">{{ provider.label }}{{ provider.configured ? '' : ' — Not configured' }}</option></select>
        <div class="model-heading"><label for="job-model">Model</label><button type="button" class="secondary" :disabled="!form.provider || modelsLoading" @click="chooseProvider(form.provider, true)">Refresh models</button></div>
        <select id="job-model" v-model="form.model" required :disabled="modelsLoading || !models.length"><option disabled value="">{{ modelsLoading ? 'Loading models…' : 'Choose model' }}</option><option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option></select>
        <p v-if="modelError" class="notice error" role="alert">{{ modelError }}</p><p v-else-if="form.provider && !modelsLoading && !models.length" class="muted">No eligible text models. Check configuration and refresh.</p>
        <p v-if="selectedProvider && !selectedProvider.local" class="muted field-help">The selected provider receives your requirements and retrieved company excerpts.</p>
        <button :disabled="!form.model || modelsLoading || !documents.length">{{ saving ? 'Creating draft…' : 'Generate job description' }}</button>
      </fieldset></form>
    </section>
    <section class="panel recent-jobs">
      <div class="model-heading"><h2>Recent jobs <span class="count">{{ jobs.length }}</span></h2><button class="secondary" :disabled="loading" @click="load">Refresh</button></div>
      <p v-if="!loading && !jobs.length" class="empty">No jobs yet. Create your first draft.</p>
      <div class="job-list job-list-scroll"><RouterLink v-for="job in jobs" :key="job.id" :to="'/jobs/' + job.id" class="job-choice job-row" :class="{ selected: detailId === job.id }"><strong>{{ job.title }}</strong><small>{{ job.generation_status === 'succeeded' ? 'Draft ready' : job.generation_status === 'manual' ? 'Manual record' : statusLabel(job.generation_status) }} · {{ new Date(job.created_at).toLocaleDateString() }}</small><small v-if="['queued', 'running', 'retry_wait'].includes(job.generation_status)">{{ job.generation_progress }}% · {{ job.generation_stage }}</small></RouterLink></div>
    </section>
    <div v-if="detailId" class="job-detail-container"><p v-if="detailLoading" class="notice" role="status">Loading job details…</p><JobDetail v-else-if="selected" :job="selected" :events="events" :busy="saving" @retry="retryJob" @updated="selectJob(detailId); load()" /></div>
  </div>
</template>
