<script setup>
import { computed, ref, watch } from 'vue'
import { request } from '../../../shared/services/api.js'
import { activeStatuses } from '../../../shared/ai/status.js'

const props = defineProps({ job: { type: Object, required: true } })
const emit = defineEmits(['updated'])
const labels = { technical_skills: 'Technical skills', relevant_experience: 'Experience', qualifications: 'Qualifications' }
const selected = ref('')
const percentage = ref(0)
const busy = ref(false)
const error = ref('')
const notice = ref('')
const weights = computed(() => props.job.score_weights || { technical_skills: 50, relevant_experience: 30, qualifications: 20 })
const approved = computed(() => props.job.approved_version === props.job.current_version && props.job.approved_version != null)
const unavailable = computed(() => busy.value || activeStatuses.has(props.job.generation_status) || !props.job.description)

watch(() => props.job.id, () => { selected.value = ''; error.value = ''; notice.value = '' })

function edit(key) {
  selected.value = key
  percentage.value = weights.value[key]
  error.value = notice.value = ''
}

async function run(action) {
  if (unavailable.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const payload = { action, base_version: props.job.current_version }
    if (action === 'edit_score_weights') {
      payload.dimension = selected.value
      payload.percentage = Number(percentage.value)
    }
    const result = await request('/jobs/' + props.job.id + '/workspace/action', { method: 'POST', timeoutMs: 65000, body: JSON.stringify(payload) })
    notice.value = result.message
    selected.value = ''
    emit('updated', props.job.id)
  } catch (exception) { error.value = exception.message }
  finally { busy.value = false }
}
</script>

<template>
  <section id="weights" class="panel workspace-weights" aria-labelledby="weights-heading">
    <div class="workspace-section-title"><h2 id="weights-heading">Score weights</h2><span class="pill">{{ approved ? 'Approved' : 'Needs approval' }}</span></div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div v-for="(label, key) in labels" :key="key" class="workspace-weight-row">
      <span>{{ label }}</span><strong>{{ weights[key] }}%</strong>
      <button type="button" class="text-button" :disabled="unavailable" @click="edit(key)">Edit</button>
    </div>
    <form v-if="selected" class="workspace-inline-form" @submit.prevent="run('edit_score_weights')">
      <label for="single-weight">{{ labels[selected] }}</label>
      <input id="single-weight" v-model.number="percentage" type="number" min="0" max="100" step="1" required>
      <span>%</span><button :disabled="unavailable || !Number.isInteger(percentage) || percentage < 0 || percentage > 100">Save</button>
      <button type="button" class="text-button" @click="selected = ''">Cancel</button>
    </form>
    <div v-if="!approved" class="workspace-panel-foot"><button class="secondary" :disabled="unavailable || !job.score_weights || !!job.pending_revision" @click="run('approve_jd')">Approve JD</button></div>
  </section>
</template>
