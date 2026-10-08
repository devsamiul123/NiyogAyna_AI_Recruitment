<script setup>
import { computed, nextTick, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import RequestState from '../../components/RequestState.vue'
import JobDetail from './JobDetail.vue'
import JobEditor from './JobEditor.vue'
import JobWeights from './JobWeights.vue'
import { request } from '../../services/api'
import { useJobWorkspace } from '../../composables/useJobWorkspace'
import { statusLabel, activeStatuses } from '../ai/status'

const route = useRoute()
const router = useRouter()
const { providers, models, documents, jobs, selected, events, eventsHasMore, historyLoading, workerStatus, loading, detailLoading, modelsLoading, saving, error, modelError, connectionError, chooseProvider, selectJob, load, submit, retryJob, refreshSelected, loadOlderHistory, loadOlderEvents, stop } = useJobWorkspace()
const form = reactive({ title: '', requirements: '', provider: '', model: '', document_ids: [] })
const detailId = computed(() => route.params.jobId || '')
const view = computed(() => route.meta.jobView || (detailId.value ? 'detail' : 'list'))
const selectedProvider = computed(() => providers.value.find(provider => provider.id === form.provider))
const deleteTarget = ref(null)
const deleting = ref(false)
const deleteError = ref('')
const deleteDialog = ref(null)
const deleteCancel = ref(null)
let deletionTrigger = null
watch(deleteTarget, async target => {
  await nextTick()
  if (target) deleteCancel.value?.focus?.()
  else deletionTrigger?.focus?.()
})
watch(() => form.provider, async provider => {
  form.model = ''
  if (provider) await chooseProvider(provider)
})
watch(models, items => {
  if (!items.some(item => item.id === form.model)) form.model = items[0]?.id || ''
})
watch(detailId, id => selectJob(id))
watch(view, () => { deleteTarget.value = null; deleteError.value = '' })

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
    if (view.value === 'create') await router.push('/jobs/' + job.id)
  }
}

async function saved(id) {
  await refreshSelected(id)
  await router.push('/jobs')
}

async function deleteJob() {
  if (deleting.value || !deleteTarget.value) return
  deleting.value = true
  deleteError.value = ''
  try {
    await request('/jobs/' + deleteTarget.value.id, { method: 'DELETE', body: JSON.stringify({ base_version: deleteTarget.value.current_version }) })
    deleteTarget.value = null
    await load()
  } catch (exception) {
    deleteError.value = exception.message
  } finally {
    deleting.value = false
  }
}

function confirmDeletion(job, event) {
  deletionTrigger = event.currentTarget
  deleteTarget.value = { ...job }
  deleteError.value = ''
}

function trapDeletionFocus(event) {
  const buttons = deleteDialog.value?.querySelectorAll?.('button:not([disabled])')
  if (!buttons?.length) return
  const first = buttons[0]
  const last = buttons[buttons.length - 1]
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
}

onMounted(initialize)
onUnmounted(stop)
</script>

<template>
  <header class="page-header jobs-header">
    <div>
      <RouterLink v-if="view !== 'list'" to="/jobs" class="jobs-back">← Back to Jobs</RouterLink>
      <template v-else>
        <p class="eyebrow">RECRUITMENT WORKSPACE</p>
        <h1>Jobs</h1>
        <p class="muted">Create, refine and manage your job descriptions.</p>
      </template>
    </div>
    <RouterLink v-if="view === 'list'" to="/jobs/new" class="button">Create job description</RouterLink>
  </header>
  <RequestState :loading="loading" :error="detailId && selected ? '' : error" @retry="initialize" />
  <p v-if="connectionError" class="notice error" role="status">{{ connectionError }} · Reconnecting automatically.</p>
  <p v-if="workerStatus && !workerStatus.online" class="notice" role="status">Processing is unavailable. Queued drafts will start when the worker reconnects.</p>
  <section v-if="view === 'create'" class="panel job-form-screen job-creation">
    <p class="eyebrow">NEW JOB DESCRIPTION</p>
    <h1>Describe the role</h1>
    <p class="muted">Start with confirmed requirements. Company documents provide context, and the generated JD will identify useful missing details.</p>
    <form @submit.prevent="create">
      <fieldset :disabled="saving || loading">
        <label for="job-title">Job title</label>
        <input id="job-title" v-model="form.title" required maxlength="200" placeholder="Frontend Developer">
        <label for="job-requirements">Role information and requirements</label>
        <textarea id="job-requirements" v-model="form.requirements" required maxlength="10000" rows="8" placeholder="Responsibilities, required and preferred skills, experience, qualifications and confirmed employment details…"></textarea>
        <label for="job-documents">Company documents</label>
        <select id="job-documents" v-model="form.document_ids" multiple size="3">
          <option v-for="document in documents" :key="document.id" :value="document.id">{{ document.filename }}</option>
        </select>
        <p class="muted field-help">Leave unselected to search all ready company documents.</p>
        <p v-if="!documents.length" class="notice">Ask an administrator to upload and process company documents before creating a draft.</p>
        <div class="jd-model-grid">
          <div>
            <label for="job-provider">Provider</label>
            <select id="job-provider" v-model="form.provider" required>
              <option disabled value="">Choose provider</option>
              <option v-for="provider in providers" :key="provider.id" :value="provider.id" :disabled="!provider.configured">{{ provider.label }}{{ provider.configured ? '' : ' — Not configured' }}</option>
            </select>
          </div>
          <div>
            <div class="model-heading">
              <label for="job-model">Model</label>
              <button type="button" class="text-button" :disabled="!form.provider || modelsLoading" @click="chooseProvider(form.provider, true)">Refresh</button>
            </div>
            <select id="job-model" v-model="form.model" required :disabled="modelsLoading || !models.length">
              <option disabled value="">{{ modelsLoading ? 'Loading models…' : 'Choose model' }}</option>
              <option v-for="model in models" :key="model.id" :value="model.id">{{ model.label }}</option>
            </select>
          </div>
        </div>
        <p v-if="modelError" class="notice error" role="alert">{{ modelError }}</p>
        <p v-else-if="form.provider && !modelsLoading && !models.length" class="muted">No eligible models. Check configuration and refresh.</p>
        <p v-if="selectedProvider && !selectedProvider.local" class="muted field-help">The selected provider receives your role information and retrieved company excerpts.</p>
        <div class="actions">
          <button :disabled="!form.title.trim() || !form.requirements.trim() || !form.model || modelsLoading || !documents.length">{{ saving ? 'Starting generation…' : 'Generate job description' }}</button>
          <RouterLink to="/jobs" class="button secondary">Cancel</RouterLink>
        </div>
      </fieldset>
    </form>
  </section>
  <section v-else-if="view === 'list'" class="jobs-library">
    <div class="jobs-library-heading">
      <h2>Recent job descriptions <span class="count">{{ jobs.length }}</span></h2>
      <button class="secondary" :disabled="loading" @click="load">Refresh jobs</button>
    </div>
    <div v-if="!loading && !jobs.length" class="panel jobs-empty">
      <h2>Your next hire starts here</h2>
      <p class="muted">Create a full job description from your role requirements and company knowledge.</p>
      <RouterLink to="/jobs/new" class="button">Create your first JD</RouterLink>
    </div>
    <div class="jobs-card-list">
      <article v-for="job in jobs" :key="job.id" class="job-card" @click="router.push('/jobs/' + job.id)">
        <div class="job-card-content">
          <h2><RouterLink :to="'/jobs/' + job.id" @click.stop>{{ job.title }}</RouterLink></h2>
          <p class="muted field-help">Created {{ new Date(job.created_at).toLocaleDateString() }} · {{ job.current_version ? 'Version ' + job.current_version : 'Preparing first version' }}</p>
          <span class="pill" :class="'job-' + job.generation_status">{{ job.approved_version != null && job.approved_version === job.current_version ? 'Approved' : job.generation_status === 'succeeded' ? 'Draft ready' : job.generation_status === 'manual' ? 'Manual draft' : statusLabel(job.generation_status) }}</span>
          <p v-if="activeStatuses.has(job.generation_status)" class="muted field-help job-card-progress">{{ job.generation_progress }}% · {{ job.generation_stage }}</p>
        </div>
        <div class="actions job-card-actions" @click.stop>
          <RouterLink :to="'/jobs/' + job.id + '/publish'" class="button secondary">Publish &amp; applications</RouterLink>
          <RouterLink :to="'/jobs/' + job.id + '/weights'" class="button secondary">Score weights</RouterLink>
          <RouterLink v-if="job.current_version" :to="'/jobs/' + job.id + '/edit'" class="button secondary">Edit</RouterLink>
          <button v-else class="secondary" disabled>Edit</button>
          <button class="text-button delete-button" :disabled="deleting" @click="confirmDeletion(job, $event)">Delete</button>
        </div>
      </article>
    </div>
    <div v-if="deleteTarget" class="jobs-delete-overlay" @click.self="!deleting && (deleteTarget = null)" @keydown.esc="!deleting && (deleteTarget = null)">
      <section ref="deleteDialog" class="panel jobs-delete-panel" role="alertdialog" aria-modal="true" aria-labelledby="delete-job-heading" aria-describedby="delete-job-description" @keydown.tab="trapDeletionFocus">
        <h2 id="delete-job-heading">Delete {{ deleteTarget.title }}?</h2>
        <p id="delete-job-description">This removes the job, history, applications and linked candidate/interview records. The worker removes private CVs and attempts to remove linked external posts.</p>
        <p v-if="deleteError" class="notice error" role="alert">{{ deleteError }}</p>
        <div class="actions">
          <button class="danger" :disabled="deleting" @click="deleteJob">{{ deleting ? 'Deleting…' : 'Confirm deletion' }}</button>
          <button ref="deleteCancel" class="secondary" :disabled="deleting" @click="deleteTarget = null">Cancel</button>
        </div>
      </section>
    </div>
  </section>
  <template v-else-if="detailId">
    <p v-if="detailLoading" class="notice" role="status">Loading job details…</p>
    <template v-else-if="selected">
      <JobEditor v-if="view === 'edit'" :key="selected.id + '-edit'" :job="selected" @saved="saved" @cancel="router.push('/jobs')" />
      <JobWeights v-else-if="view === 'weights'" :key="selected.id + '-weights'" :job="selected" @updated="refreshSelected" />
      <JobDetail v-else :key="selected.id" :job="selected" :events="events" :providers="providers" :busy="saving" :history-loading="historyLoading" :events-has-more="eventsHasMore" :workspace-error="error" @retry="retryJob" @updated="refreshSelected" @older-history="loadOlderHistory" @older-events="loadOlderEvents" />
    </template>
  </template>
</template>
