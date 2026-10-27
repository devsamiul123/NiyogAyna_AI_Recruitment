<script setup>
import { onUnmounted, reactive, ref } from 'vue'
import { request } from '../../../shared/services/api'
import { takeRequirementReview } from '../feasibility/reviewDrafts.js'

const props = defineProps({ job: { type: Object, required: true } })
const emit = defineEmits(['saved', 'cancel'])
const form = reactive({ title: props.job.title, description: props.job.description, base_version: props.job.current_version })
const saving = ref(false)
const error = ref('')
const requirementReview = takeRequirementReview(props.job)
let stopped = false
onUnmounted(() => { stopped = true })

async function save() {
  if (saving.value) return
  saving.value = true
  error.value = ''
  try {
    await request('/jobs/' + props.job.id, { method: 'PATCH', body: JSON.stringify(form) })
    if (!stopped) emit('saved', props.job.id)
  } catch (exception) {
    error.value = exception.message
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="panel job-form-screen">
    <p class="eyebrow">MANUAL EDIT</p>
    <h1>Edit job description</h1>
    <p class="muted">Save your own wording. Regenerate from job details whenever you want AI to incorporate further changes.</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <aside v-if="requirementReview" class="notice"><strong>Requirement change for review</strong><p>{{ requirementReview }}</p><p>The saved description below is ready for your own edits.</p></aside>
    <form @submit.prevent="save">
      <fieldset :disabled="saving">
        <label for="edit-jd-title">Title</label>
        <input id="edit-jd-title" v-model="form.title" required maxlength="200">
        <label for="edit-jd-body">Body description</label>
        <textarea id="edit-jd-body" v-model="form.description" required maxlength="30000" rows="22"></textarea>
        <p v-if="form.base_version !== job.current_version" class="notice">The saved JD changed. Keep a copy of your edits and reopen the editor before saving.</p>
        <div class="actions">
          <button :disabled="!form.title.trim() || !form.description.trim()">{{ saving ? 'Saving…' : 'Save' }}</button>
          <button type="button" class="secondary" @click="emit('cancel')">Cancel</button>
        </div>
      </fieldset>
    </form>
  </section>
</template>
