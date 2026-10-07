<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { request } from '../../services/api'
import { statusLabel, activeStatuses } from '../ai/status'
const props = defineProps({ job: { type: Object, required: true }, events: { type: Array, default: () => [] }, busy: Boolean })
const emit = defineEmits(['retry', 'updated'])
const editing = ref(false)
const saving = ref(false)
const error = ref('')
const editForm = reactive({ title: '', description: '' })
const active = computed(() => activeStatuses.has(props.job.generation_status))
const stages = ['prepare', 'retrieve', 'compose', 'generate', 'validate', 'save', 'complete']
const labels = { queued: 'Queued', prepare: 'Check requirements', retrieve: 'Retrieve evidence', compose: 'Prepare prompt', generate: 'Generate sections', validate: 'Validate sections', save: 'Save draft', complete: 'Draft ready', retry: 'Retry scheduled', failed: 'Generation failed' }
watch(() => props.job.id, () => { editing.value = false; error.value = '' })
function edit() {
  Object.assign(editForm, { title: props.job.title, description: props.job.description })
  editing.value = true
}
async function save() {
  saving.value = true
  error.value = ''
  try {
    await request('/jobs/' + props.job.id, { method: 'PATCH', body: JSON.stringify(editForm) })
    editing.value = false
    emit('updated')
  } catch (exception) {
    error.value = exception.message
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="panel job-detail">
    <div class="model-heading"><div><p class="eyebrow">JOB DETAILS</p><h2>{{ job.title }}</h2></div><span class="pill">{{ job.generation_status === 'succeeded' ? 'Draft ready' : job.generation_status === 'manual' ? 'Manual record' : statusLabel(job.generation_status) }}</span></div>
    <template v-if="job.generation">
      <div class="workflow-meter" role="progressbar" aria-label="Job workflow completion" :aria-valuenow="job.generation_progress" aria-valuemin="0" aria-valuemax="100"><div :style="{ width: job.generation_progress + '%' }" :class="{ 'meter-active': active }"></div></div>
      <div class="workflow-caption"><span>{{ labels[job.generation_stage] || job.generation_stage }} · Attempt {{ job.generation.attempts }} of {{ job.generation.max_attempts }}</span><span>{{ job.generation_progress }}%</span></div>
      <p v-if="active && job.generation_stage === 'generate'" class="muted" role="status">{{ job.generation.output_chars ? job.generation.output_chars.toLocaleString() + ' characters received' : 'Waiting for model output…' }} · Percentage tracks completed workflow stages.</p>
      <ol class="workflow-steps" aria-label="Workflow stages"><li v-for="stage in stages" :key="stage" :class="{ complete: stages.indexOf(stage) < stages.indexOf(job.generation_stage), current: job.generation_stage === stage }">{{ labels[stage] }}</li></ol>
      <p v-if="job.generation_error" class="notice error" role="alert">{{ job.generation_error }}</p>
      <p v-if="job.generation.next_retry_at" class="muted">Retry scheduled: {{ new Date(job.generation.next_retry_at).toLocaleTimeString() }}</p>
      <button v-if="job.generation_status === 'failed'" :disabled="busy" @click="emit('retry')">Retry generation</button>
    </template>
    <div class="job-detail-scroll">
      <template v-if="job.sections">
        <section class="job-section"><h3>Company overview</h3><p class="record-description">{{ job.sections.company_overview }}</p></section>
        <div class="job-section-grid">
          <section class="job-section"><h3>Responsibilities</h3><ul><li v-for="item in job.sections.responsibilities" :key="item">{{ item }}</li></ul></section>
          <section class="job-section"><h3>Skills</h3><ul><li v-for="skill in job.sections.skills" :key="skill.name">{{ skill.name }} <span class="pill">{{ skill.required ? 'Required' : 'Preferred' }}</span></li></ul></section>
          <section class="job-section"><h3>Qualifications</h3><ul><li v-for="item in job.sections.qualifications" :key="item">{{ item }}</li></ul></section>
          <section class="job-section"><h3>Experience</h3><p>{{ job.sections.experience.description }}</p><p v-if="job.sections.experience.minimum_years !== null" class="muted">Minimum {{ job.sections.experience.minimum_years }} years</p></section>
        </div>
        <section class="job-section"><h3>Job details</h3><dl class="job-facts"><template v-for="(value, key) in job.sections.job_details" :key="key"><dt>{{ key.replaceAll('_', ' ') }}</dt><dd>{{ value || 'Not specified' }}</dd></template></dl></section>
        <section class="job-section"><h3>Company evidence</h3><p v-for="source in job.sources" :key="source.chunk_id">{{ source.filename }} · {{ source.location }} · Chunk {{ source.position }} <span v-if="!source.available" class="pill job-failed">Source no longer available</span></p></section>
        <details class="job-section"><summary>Generation details</summary><p class="muted">Version {{ job.current_version }} · {{ job.version_metadata.provider }} · {{ job.version_metadata.model }}</p><p class="record-description">{{ job.requirements }}</p></details>
        <p class="muted">Generated draft. Review before approval or publication.</p>
      </template>
      <template v-else-if="!job.generation">
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <form v-if="editing" @submit.prevent="save"><fieldset :disabled="saving"><label for="legacy-title">Job title</label><input id="legacy-title" v-model="editForm.title" required maxlength="200"><label for="legacy-description">Description</label><textarea id="legacy-description" v-model="editForm.description" required maxlength="10000" rows="8"></textarea><div class="actions"><button>Save changes</button><button type="button" class="secondary" @click="editing = false">Cancel</button></div></fieldset></form>
        <template v-else><p class="record-description">{{ job.description }}</p><button class="secondary" @click="edit">Edit job</button></template>
      </template>
      <p v-else-if="active" class="empty">Your job description will appear here after validation and saving.</p>
      <details v-if="events.length" class="job-section"><summary>Processing history</summary><ol class="job-timeline"><li v-for="event in events" :key="event.id"><strong>{{ event.message }}</strong><small>{{ new Date(event.created_at).toLocaleTimeString() }} · Attempt {{ event.attempt }}</small></li></ol></details>
    </div>
  </section>
</template>
