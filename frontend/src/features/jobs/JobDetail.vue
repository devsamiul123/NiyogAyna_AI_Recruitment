<script setup>
import { computed, onUnmounted, reactive, ref } from 'vue'
import { useAISelection } from '../../shared/ai/useAISelection.js'
import { request } from '../../shared/services/api'
import { statusLabel, activeStatuses } from '../../shared/ai/status'
import JobDocument from './JobDocument.vue'
import { executionEvents } from './document.js'

const props = defineProps({ job: { type: Object, required: true }, events: { type: Array, default: () => [] }, busy: Boolean, historyLoading: Boolean, eventsHasMore: Boolean, workspaceError: String })
const emit = defineEmits(['retry', 'updated', 'older-history', 'older-events'])
const saving = ref(false)
const error = ref('')
const ai = useAISelection()
const { ready: aiReady } = ai
const form = reactive({ prompt: '' })
const active = computed(() => activeStatuses.has(props.job.generation_status))
const approved = computed(() => props.job.approved_version != null && props.job.approved_version === props.job.current_version)
const olderHistory = computed(() => (props.job.generation_history?.length || 0) < props.job.generation_count)
const executionMessages = computed(() => executionEvents(props.events, props.job.generation?.id))
const steps = [
  { stage: 'prepare', label: 'Check role information' },
  { stage: 'retrieve', label: 'Retrieve company evidence' },
  { stage: 'compose', label: 'Prepare the document prompt' },
  { stage: 'generate', label: 'Write the complete JD' },
  { stage: 'validate', label: 'Prepare the completed document' },
  { stage: 'recommend', label: 'Review missing information' },
  { stage: 'save', label: 'Save the JD and revision' },
]
const currentStep = computed(() => {
  if (props.job.generation_status === 'succeeded') return steps.length
  const current = steps.findIndex(step => step.stage === props.job.generation_stage)
  if (current >= 0) return current
  return Math.max(-1, ...executionMessages.value.map(event => steps.findIndex(step => step.stage === event.stage)))
})
const errors = computed(() => [error.value, props.workspaceError, props.job.generation_error].filter(Boolean))
let stopped = false
onUnmounted(() => { stopped = true })

async function mutate(path, payload) {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await request('/jobs/' + props.job.id + path, { method: 'POST', ...(payload ? { body: JSON.stringify(payload) } : {}) })
    if (!stopped) emit('updated', props.job.id)
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally {
    saving.value = false
  }
}

async function regenerate() {
  if (active.value || !form.prompt.trim() || !ai.ready.value) return
  await mutate('/revise', { ...form, ...ai.selection(), base_version: props.job.current_version })
}

function timestamp(value) {
  return new Date(value).toLocaleString()
}

function shortInformation(message) {
  const text = message.trim().split(/(?<=[.!?])\s/)[0]
  const short = text.split(/\s+/).slice(0, 18).join(' ').slice(0, 140)
  return short + (short.length < text.length ? '…' : '')
}
</script>

<template>
  <div class="jd-detail-layout">
    <div class="jd-main-column">
      <section class="panel jd-paper">
        <div class="jd-document-header">
          <p class="eyebrow">JOB DESCRIPTION</p>
          <span class="pill">{{ approved ? 'Approved' : job.description ? 'Draft' : statusLabel(job.generation_status) }}</span>
          <h1>{{ job.title }}</h1>
          <p class="muted">
            {{ job.description ? 'Saved version ' + job.current_version : 'Your document is being prepared' }}
            <template v-if="job.version_metadata"> · {{ timestamp(job.version_metadata.created_at) }}</template>
          </p>
        </div>
        <div class="actions jd-document-actions"><RouterLink v-if="job.current_version" :to="'/jobs/' + job.id + '/feasibility'" class="button secondary">Requirement feasibility</RouterLink><RouterLink :to="'/jobs/' + job.id + '/publish'" class="button secondary">Publish &amp; applications</RouterLink><RouterLink :to="'/jobs/' + job.id + '/weights'" class="button secondary">Score weights</RouterLink><RouterLink v-if="job.current_version" :to="'/jobs/' + job.id + '/edit'" class="button secondary">Edit</RouterLink></div>
        <div class="jd-document-scroll" role="region" aria-label="Job description content" tabindex="0">
          <JobDocument v-if="job.description" :text="job.description" />
          <div v-else class="jd-awaiting">
            <h2>Creating your job description</h2>
            <p class="muted">The full document will appear here when generation completes. Follow the workflow on the right.</p>
          </div>
          <details v-if="job.sources?.length" class="jd-source-note">
            <summary>Company references used for this generation</summary>
            <ul>
              <li v-for="source in job.sources" :key="source.chunk_id">
                {{ source.filename }}
                ·
                {{ source.location }}
                <span v-if="!source.available" class="text-error"> · Source unavailable</span>
              </li>
            </ul>
            <p class="muted field-help">References show material supplied to the model. Review generated claims against these documents.</p>
          </details>
        </div>
      </section>
    </div>
    <aside class="jd-workflow-column">
      <section class="panel jd-workflow" aria-labelledby="workflow-heading">
        <div class="model-heading"><h2 id="workflow-heading">Workflow progress</h2><span class="pill">{{ job.generation_progress }}%</span></div>
        <p class="muted">{{ job.generation?.workflow === 'job_revision' ? 'Latest document update' : 'Job description creation' }}</p>
        <p v-if="job.generation" class="workflow-attempts" role="status">Attempts {{ job.generation.attempts ?? 0 }}/{{ job.generation.max_attempts }}</p>
        <progress class="job-progress" :value="job.generation_progress" max="100" aria-label="Job generation progress"></progress>
        <ol v-if="job.generation" class="jd-execution-steps">
          <li v-for="(step, index) in steps" :key="step.stage" :class="{ complete: currentStep > index, current: currentStep === index && active }">
            <span class="step-number">{{ index + 1 }}</span>
            <span>{{ step.label }}</span>
            <small>{{ currentStep > index ? 'Done' : currentStep === index && active ? 'In progress' : currentStep === index && job.generation_status === 'failed' ? 'Stopped' : 'Pending' }}</small>
          </li>
        </ol>
        <p v-else class="muted field-help">No AI generation has run for this JD yet.</p>
        <p v-if="active" class="muted field-help" role="status">{{ job.generation?.output_chars ? job.generation.output_chars.toLocaleString() + ' characters received' : 'Waiting for the next workflow step…' }}</p>
        <p v-if="job.generation?.next_retry_at" class="muted field-help">Retry scheduled: {{ timestamp(job.generation.next_retry_at) }}</p>
        <div v-if="errors.length" class="jd-errors" role="alert"><p v-for="(message, index) in errors" :key="index">{{ message }}</p></div>
        <button v-if="job.generation_status === 'failed'" class="secondary" :disabled="busy || saving" @click="emit('retry')">Retry generation</button>
        <details v-if="executionMessages.length" class="jd-progress-messages">
          <summary>Execution messages</summary>
          <ol reversed>
            <li v-for="event in executionMessages" :key="event.id" :value="event.sequence">
              <p>{{ event.message }}</p>
              <p v-if="event.error_message" class="text-error">{{ event.error_message }}</p>
              <small>
                {{ timestamp(event.created_at) }}
                · Attempt
                {{ event.attempt }}
                <template v-if="event.output_chars"> · {{ event.output_chars }} characters</template>
              </small>
            </li>
          </ol>
          <button v-if="eventsHasMore" class="secondary" :disabled="historyLoading" @click="emit('older-events')">Load earlier messages</button>
        </details>
      </section>
      <section class="panel jd-history" aria-labelledby="revision-history-heading">
        <h2 id="revision-history-heading">Version history</h2>
        <p class="muted field-help">Newest requests first</p>
        <p v-if="!job.generation_history?.length" class="empty">No generation requests yet.</p>
        <details v-if="job.generation_history?.length" class="jd-request-history">
          <summary>Generation requests</summary>
          <div v-for="generation in job.generation_history" :key="generation.id" class="record">
            <strong>
              {{ generation.workflow === 'manual_update' ? 'Manual update' : generation.workflow === 'job_revision' ? 'Update' : 'Creation' }}
              ·
              {{ generation.status }}
              <template v-if="generation.version"> · Version {{ generation.version }}</template>
            </strong>
            <p class="muted field-help">
              {{ timestamp(generation.created_at) }}
              <template v-if="generation.provider"> · {{ generation.provider }} · {{ generation.model }}</template>
            </p>
            <p class="record-description">{{ generation.prompt }}</p>
            <p v-if="generation.error_message" class="text-error">{{ generation.error_message }}</p>
          </div>
        </details>
        <button v-if="olderHistory" class="secondary" :disabled="historyLoading" @click="emit('older-history')">Load older history</button>
        <section v-if="job.pending_revision" class="notice legacy-preview">
          <h3>Earlier revision awaiting review</h3>
          <p class="muted">Discard this earlier preview to regenerate from the current saved JD.</p>
          <div class="actions">
            <button class="secondary" :disabled="saving" @click="mutate('/revisions/' + job.pending_revision.id + '/reject')">Discard earlier revision</button>
          </div>
        </section>
      </section>
      <section v-if="job.description" class="panel jd-recommendations" aria-labelledby="information-heading">
        <h2 id="information-heading">Missing or Recommended Information</h2>
        <p v-if="job.information_status === 'unavailable'" class="muted field-help">Suggestions unavailable. Review the JD or regenerate.</p>
        <ul v-if="job.missing_information?.length">
          <li v-for="(item, index) in job.missing_information" :key="index">{{ shortInformation(item.message) }}</li>
        </ul>
        <p v-else class="muted field-help">{{ job.recommendations_generated ? 'No additional details identified.' : 'Regenerate to identify missing details.' }}</p>
      </section>
    </aside>
    <form v-if="job.description" class="jd-refinement" @submit.prevent="regenerate">
      <div class="refinement-heading">
        <span class="refinement-mark" aria-hidden="true">↻</span>
        <div>
          <p class="eyebrow">DOCUMENT UPDATE</p>
          <h2>Refine this job description</h2>
          <p class="muted">Supply missing details or correct the wording. Each successful update saves a complete new version.</p>
        </div>
      </div>
      <fieldset :disabled="saving || busy || active || !!job.pending_revision">
        <label for="revision-prompt">Additional information or corrections</label>
        <textarea id="revision-prompt" v-model="form.prompt" required maxlength="10000" rows="3" placeholder="Add confirmed details, change requirements, or explain what should be improved…"></textarea>
        <p class="muted field-help">Uses the current saved JD and your new instructions. Cloud providers receive this information and retrieved company excerpts. Failed updates keep the saved JD.</p>
        <div class="actions">
          <button :disabled="!form.prompt.trim() || !aiReady">{{ active || saving ? 'Updating JD…' : 'Regenerate JD' }}</button>
          <span class="muted field-help">Your instructions remain here for further corrections.</span>
        </div>
      </fieldset>
    </form>
  </div>
</template>
