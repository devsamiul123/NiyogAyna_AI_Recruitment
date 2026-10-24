<script setup>
import { computed, onUnmounted, reactive, ref, watch } from 'vue'
import { request } from '../../shared/services/api'
import { activeStatuses } from '../../shared/ai/status'

const props = defineProps({ job: { type: Object, required: true } })
const emit = defineEmits(['updated'])
const weights = reactive({ technical_skills: 50, relevant_experience: 30, qualifications: 20 })
const labels = { technical_skills: 'Technical skills', relevant_experience: 'Relevant experience', qualifications: 'Academic or professional qualifications' }
const dirty = ref(false)
const baseVersion = ref(props.job.current_version)
const saving = ref(false)
const error = ref('')
const message = ref('')
const total = computed(() => Object.values(weights).reduce((sum, value) => sum + Number(value), 0))
const valid = computed(() => total.value === 100 && Object.values(weights).every(value => Number.isInteger(value) && value >= 0 && value <= 100))
const approved = computed(() => props.job.approved_version != null && props.job.approved_version === props.job.current_version)
const active = computed(() => activeStatuses.has(props.job.generation_status))
let stopped = false
onUnmounted(() => { stopped = true })

watch(() => [props.job.score_weights, props.job.current_version], ([value, version]) => {
  if (dirty.value) return
  Object.assign(weights, value || { technical_skills: 50, relevant_experience: 30, qualifications: 20 })
  baseVersion.value = version
}, { immediate: true })

async function mutate(path, payload, method) {
  if (saving.value) return
  saving.value = true
  error.value = ''
  message.value = ''
  try {
    const result = await request('/jobs/' + props.job.id + path, { method, body: JSON.stringify(payload) })
    dirty.value = false
    baseVersion.value = result.current_version
    message.value = path === '/weights' ? 'Score weights saved.' : 'Saved version approved for publication.'
    if (!stopped) emit('updated', props.job.id)
  } catch (exception) {
    error.value = exception.message
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="panel job-form-screen">
    <p class="eyebrow">SCORING CONFIGURATION</p>
    <h1>{{ job.title }}</h1>
    <p class="muted">Set how job-related skills, experience and qualifications contribute to future candidate scoring.</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="message" class="notice" role="status">{{ message }}</p>
    <form @submit.prevent="mutate('/weights', { score_weights: { ...weights }, base_version: baseVersion }, 'PUT')">
      <fieldset :disabled="saving || active || !job.description">
        <h2>Score weights</h2>
        <div v-for="(label, key) in labels" :key="key" class="weight-row">
          <label :for="'weight-' + key">{{ label }}</label>
          <div>
            <input :id="'weight-' + key" v-model.number="weights[key]" type="number" min="0" max="100" step="1" required @input="dirty = true">
            <span>%</span>
          </div>
        </div>
        <p :class="{ 'text-error': !valid }">Total: {{ total }}% · Must equal 100%.</p>
        <p v-if="dirty && baseVersion !== job.current_version" class="notice">The saved JD changed. Keep a copy of these weights and reopen this screen before saving.</p>
        <button :disabled="!valid || baseVersion !== job.current_version">Save score weights</button>
      </fieldset>
    </form>
    <section class="approval-panel">
      <h2>Publication approval</h2>
      <p class="muted">Review the complete JD before approval. Changes to the JD or weights require approval again.</p>
      <p v-if="approved" class="notice">Version {{ job.approved_version }} approved on {{ new Date(job.approved_at).toLocaleString() }}.</p>
      <button v-else class="secondary" :disabled="saving || dirty || active || !!job.pending_revision || !job.score_weights || !job.description" @click="mutate('/approve', { base_version: job.current_version }, 'POST')">Approve saved version for publication</button>
    </section>
  </section>
</template>
