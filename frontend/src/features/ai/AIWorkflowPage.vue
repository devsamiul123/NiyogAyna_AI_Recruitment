<script setup>
import { onMounted, onUnmounted, reactive } from 'vue'
import RequestState from '../../components/RequestState.vue'
import { useAISelection } from '../../composables/useAISelection.js'
import { useAIWorkflow } from '../../composables/useAIWorkflow'
import { canRetry, statusLabel } from './status'
const ai = useAISelection()
const { ready: aiReady } = ai
const { jobs, selected, events, workerStatus, loading, saving, error, connectionError, load, selectJob, submit, retryJob, stop } = useAIWorkflow()
const form = reactive({ prompt: '' })
async function start() {
  if (!ai.ready.value) return
  if (await submit({ ...form, ...ai.selection() })) form.prompt = ''
}
async function initialize() {
  await load()
}
function date(value) {
  return new Date(value.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`).toLocaleString()
}
onMounted(initialize)
onUnmounted(stop)
</script>
<template>
  <header class="page-header"><p class="eyebrow">AI WORKSPACE</p><h1>Run an AI request</h1><p class="muted">Choose a model, submit a sample prompt, and follow its progress. You can keep using the workspace while it runs.</p></header>
  <RequestState :loading="loading" :error="error" @retry="initialize" />
  <p v-if="connectionError" class="notice error" role="status">{{ connectionError }} Status checks reconnect automatically.</p>
  <p v-if="workerStatus && !workerStatus.online" class="notice" role="status">AI processing is unavailable. Queued requests will start when it reconnects.</p>
  <div class="workspace-grid">
    <section class="panel"><h2>New request</h2>
      <form @submit.prevent="start"><fieldset :disabled="saving || loading">
        <label for="ai-prompt">Prompt</label><textarea id="ai-prompt" v-model="form.prompt" required maxlength="20000" rows="6" placeholder="Explain three useful skills for a frontend developer." />
        <button type="submit" :disabled="!aiReady || !form.prompt.trim()">{{ saving ? 'Queuing request…' : 'Run request' }}</button>
      </fieldset></form>
    </section>
    <section class="panel"><h2>Request progress</h2><p v-if="!selected" class="empty">Submit a request to see its progress.</p>
      <template v-else><span class="pill" :class="`job-${selected.status}`">{{ statusLabel(selected.status) }}</span><p class="candidate-note">{{ selected.provider }} · {{ selected.model }}</p>
        <progress class="job-progress" :value="selected.progress" max="100" :aria-label="`Workflow progress: ${selected.progress}%`" /><p class="muted">{{ selected.progress }}% · {{ selected.stage }} · Attempt {{ selected.attempts }} of {{ selected.max_attempts }}</p>
        <p v-if="selected.status === 'queued'" class="notice">Waiting for the AI worker.</p>
        <p v-if="selected.next_retry_at" class="notice">Automatic retry scheduled for {{ date(selected.next_retry_at) }}.</p>
        <p v-if="selected.error_message" class="notice error" role="alert">{{ selected.error_message }}</p>
        <button v-if="canRetry(selected)" type="button" :disabled="saving" @click="retryJob(selected)">{{ saving ? 'Queuing retry…' : 'Retry request' }}</button>
        <section v-if="selected.result" class="ai-result"><h2>Response</h2><p>{{ selected.result }}</p></section>
        <ol v-if="events.length" class="job-timeline"><li v-for="event in events" :key="event.id"><strong>{{ event.message }}</strong><small>{{ date(event.created_at) }} · Attempt {{ event.attempt }}</small></li></ol>
      </template>
    </section>
  </div>
  <section class="panel getting-started"><h2>Recent requests</h2><p v-if="!jobs.length" class="empty">No requests yet.</p><div class="job-list"><button v-for="job in jobs" :key="job.id" type="button" class="job-choice" :class="{ selected: selected?.id === job.id }" @click="selectJob(job)"><span>{{ job.model }}</span><small>{{ statusLabel(job.status) }} · {{ date(job.created_at) }}</small></button></div></section>
</template>
