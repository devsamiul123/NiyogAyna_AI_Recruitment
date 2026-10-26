<script setup>
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { useAISelection } from '../../../shared/ai/useAISelection.js'
import { activeStatuses, statusLabel } from '../../../shared/ai/status.js'
import { request } from '../../../shared/services/api.js'
import JobDocument from '../JobDocument.vue'
import ScoreWeightsPanel from './ScoreWeightsPanel.vue'
import PublishingPanel from './PublishingPanel.vue'
import './workspace.css'

const props = defineProps({ job: { type: Object, required: true }, busy: Boolean, workspaceError: String })
const emit = defineEmits(['retry', 'updated'])
const ai = useAISelection()
const form = reactive({ message: '' })
const workspace = ref({ history: [], postings: [], public_link: { status: 'stopped', url: '' } })
const hasOlderHistory = ref(false)
const loadingOlder = ref(false)
const sending = ref(false)
const error = ref('')
const reply = ref('')
const linksRevision = ref(0)
let stopped = false
let sequence = 0
let timer

const stages = [
  { id: 'generate', label: 'Generate & save JD' }, { id: 'approve', label: 'Approve JD' },
  { id: 'intake', label: 'Open applications' }, { id: 'tunnel', label: 'Start live link' },
  { id: 'publish', label: 'Publish JD' }
]
const active = computed(() => activeStatuses.has(props.job.generation_status))
const approved = computed(() => props.job.approved_version != null && props.job.approved_version === props.job.current_version)
const currentPosts = computed(() => (workspace.value.postings || []).filter(post => post.version === props.job.current_version))
const steps = computed(() => stages.map(stage => {
  if (stage.id === 'generate') return { ...stage, complete: !!props.job.description && !active.value && props.job.generation_status !== 'failed', current: active.value, attention: props.job.generation_status === 'failed' }
  if (stage.id === 'approve') return { ...stage, complete: approved.value }
  if (stage.id === 'intake') return { ...stage, complete: props.job.intake_status === 'open' }
  if (stage.id === 'tunnel') return { ...stage, complete: workspace.value.public_link?.status === 'running', current: workspace.value.public_link?.status === 'starting' }
  return { ...stage, complete: currentPosts.value.some(post => post.status === 'succeeded'), current: currentPosts.value.some(post => ['queued', 'running', 'retry_wait'].includes(post.status)), attention: currentPosts.value.some(post => ['failed', 'uncertain'].includes(post.status)) }
}))

async function loadWorkspace() {
  const requestId = ++sequence
  try {
    const result = await request('/jobs/' + props.job.id + '/workspace')
    if (stopped || requestId !== sequence) return
    const previous = workspace.value.history || []
    const merged = new Map(previous.map(item => [item.kind + '-' + item.id, item]))
    for (const item of result.history) merged.set(item.kind + '-' + item.id, item)
    workspace.value = { ...result, history: [...merged.values()].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id.localeCompare(a.id)) }
    if (!previous.length) hasOlderHistory.value = !!result.history_has_more
  } catch (exception) { if (!stopped && requestId === sequence) error.value = exception.message }
}

async function loadOlderHistory() {
  if (loadingOlder.value || !hasOlderHistory.value) return
  loadingOlder.value = true
  const jobId = props.job.id
  try {
    const result = await request('/jobs/' + jobId + '/workspace?offset=' + workspace.value.history.length + '&limit=40')
    if (stopped || props.job.id !== jobId) return
    const merged = new Map(workspace.value.history.map(item => [item.kind + '-' + item.id, item]))
    for (const item of result.history) merged.set(item.kind + '-' + item.id, item)
    workspace.value = { ...workspace.value, history: [...merged.values()].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id.localeCompare(a.id)) }
    hasOlderHistory.value = !!result.history_has_more
  } catch (exception) { if (!stopped) error.value = exception.message }
  finally { loadingOlder.value = false }
}

async function refresh() {
  emit('updated', props.job.id)
  await loadWorkspace()
}

async function send() {
  if (sending.value || !form.message.trim() || !ai.ready.value) return
  sending.value = true
  error.value = reply.value = ''
  try {
    const result = await request('/jobs/' + props.job.id + '/workspace/chat', { method: 'POST', timeoutMs: 150000, body: JSON.stringify({
      message: form.message.trim(), ...ai.selection(), base_version: props.job.current_version
    }) })
    if (stopped) return
    reply.value = result.message
    form.message = ''
    if (result.action === 'save_application_links' || result.steps?.includes('save_application_links')) linksRevision.value++
    if (result.action !== 'explain') await refresh()
  } catch (exception) { if (!stopped) error.value = exception.message }
  finally { sending.value = false }
}

async function discardRevision() {
  try {
    await request('/jobs/' + props.job.id + '/revisions/' + props.job.pending_revision.id + '/reject', { method: 'POST' })
    await refresh()
  } catch (exception) { error.value = exception.message }
}

function timestamp(value) { return new Date(value).toLocaleString() }
function shortInformation(message) { return message.trim().split(/(?<=[.!?])\s/)[0].split(/\s+/).slice(0, 18).join(' ').slice(0, 140) }

watch(() => props.job.id, () => { workspace.value = { history: [], postings: [], public_link: { status: 'stopped', url: '' } }; hasOlderHistory.value = false; loadWorkspace() })
onMounted(() => { loadWorkspace(); timer = setInterval(loadWorkspace, 3000) })
onUnmounted(() => { stopped = true; sequence++; clearInterval(timer) })
</script>

<template>
  <div class="job-workspace">
    <section class="panel workspace-progress" aria-labelledby="workflow-heading">
      <div class="workspace-section-title"><h2 id="workflow-heading">Workflow progress</h2><span v-if="active" class="pill">{{ job.generation_progress }}%</span></div>
      <div class="workspace-steps-scroll" role="region" aria-label="Job workflow steps" tabindex="0">
        <ol class="workspace-steps">
          <li v-for="(step, index) in steps" :key="step.id" :class="{ complete: step.complete, current: step.current, attention: step.attention }" :aria-current="step.current ? 'step' : undefined">
            <span class="workspace-step-marker" :aria-label="'Step ' + (index + 1)">{{ step.complete ? '✓' : step.attention ? '!' : index + 1 }}</span>
            <strong>{{ step.label }}</strong>
          </li>
        </ol>
      </div>
      <div class="workspace-progress-foot"><span v-if="active" role="status">{{ statusLabel(job.generation_status) }} · {{ job.generation_stage }}</span><span v-else-if="job.generation_status === 'failed'">JD generation needs attention.</span><span v-else-if="approved">JD approved · Version {{ job.current_version }}</span><span v-else>Save weights and approve the JD before opening applications.</span><button v-if="job.generation_status === 'failed'" class="text-button" :disabled="busy" @click="emit('retry')">Retry JD</button></div>
    </section>

    <div class="workspace-document-grid">
      <section class="panel workspace-document" aria-labelledby="jd-heading">
        <div class="workspace-document-heading"><div><h1 id="jd-heading">{{ job.title }}</h1><span class="muted">JD · Version {{ job.current_version || 'pending' }}</span></div><div class="workspace-document-actions"><span class="pill">{{ approved ? 'Approved' : job.description ? 'Draft' : statusLabel(job.generation_status) }}</span><RouterLink v-if="job.current_version" :to="'/jobs/' + job.id + '/edit'" class="text-button">Edit</RouterLink><RouterLink v-if="job.current_version" :to="'/jobs/' + job.id + '/feasibility'" class="text-button">Advisor</RouterLink></div></div>
        <div class="workspace-document-scroll" role="region" aria-label="Job description content" tabindex="0"><JobDocument v-if="job.description" :text="job.description" /><p v-else class="muted">The JD will appear when generation finishes.</p>
          <details v-if="job.sources?.length" class="workspace-sources"><summary>Company sources ({{ job.sources.length }})</summary><ul><li v-for="(source, index) in job.sources" :key="index">{{ source.filename || source.title || 'Company document' }} <span v-if="source.location" class="muted">· {{ source.location }}</span></li></ul></details>
        </div>
        <div class="workspace-instruction">
          <p v-if="error || workspaceError || job.generation_error" class="notice error" role="alert">{{ error || workspaceError || job.generation_error }}</p>
          <p v-if="reply" class="notice" role="status">{{ reply }}</p>
          <form @submit.prevent="send"><input id="job-instruction" v-model="form.message" type="text" maxlength="1000" aria-label="Job instruction" placeholder="Revise the JD, update score weights, open applications, publish JD, or start a live link"><button :disabled="sending || !ai.ready.value || !form.message.trim()" :title="!ai.ready.value ? 'Choose a text model from AI Provider' : ''">{{ sending ? 'Working…' : 'Send' }}</button></form>
        </div>
      </section>
      <aside class="workspace-aside">
        <section v-if="job.description" class="panel workspace-insights"><h2>Missing information</h2><p v-if="job.information_status === 'unavailable'" class="muted">Suggestions are unavailable.</p><ul v-else-if="job.missing_information?.length"><li v-for="(item, index) in job.missing_information" :key="index">{{ shortInformation(item.message) }}</li></ul><p v-else class="muted">No additional details identified.</p></section>
        <ScoreWeightsPanel :job="job" @updated="refresh" />
        <section v-if="job.pending_revision" class="panel workspace-insights"><h2>Earlier draft awaiting review</h2><p class="muted">Discard it to request another revision.</p><button class="secondary" @click="discardRevision">Discard draft</button></section>
      </aside>
    </div>

    <div class="workspace-bottom-grid"><PublishingPanel :job="job" :workspace="workspace" :links-revision="linksRevision" @updated="refresh" />
    <section class="panel workspace-history" aria-labelledby="workspace-history-heading"><div class="workspace-section-title"><h2 id="workspace-history-heading">History</h2></div><p v-if="!workspace.history?.length" class="muted">No job activity yet.</p>
      <div v-else class="workspace-history-list"><article v-for="entry in workspace.history" :key="entry.kind + '-' + entry.id" class="workspace-history-row"><span class="workspace-history-icon">{{ entry.kind === 'publication' ? '↗' : entry.kind === 'jd' ? '▤' : '✓' }}</span><div><strong>{{ entry.summary }}</strong><span class="muted">Version {{ entry.version || 'pending' }} · {{ timestamp(entry.created_at) }}</span><details v-if="entry.prompt" class="workspace-history-details"><summary>Instruction &amp; model</summary><p>{{ entry.prompt }}</p><span v-if="entry.provider" class="muted">{{ entry.provider }} · {{ entry.model }}</span></details><p v-if="entry.error_message" class="text-error">{{ entry.error_message }}</p></div><span class="pill">{{ entry.status }}</span><a v-if="entry.post_url" :href="entry.post_url" target="_blank" rel="noopener noreferrer">View ↗</a></article></div>
      <button v-if="hasOlderHistory" class="text-button workspace-more-history" :disabled="loadingOlder" @click="loadOlderHistory">{{ loadingOlder ? 'Loading…' : 'Load older' }}</button>
    </section>
    </div>
  </div>
</template>
