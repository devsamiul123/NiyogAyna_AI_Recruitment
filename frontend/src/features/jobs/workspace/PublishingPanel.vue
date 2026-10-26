<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { request } from '../../../shared/services/api.js'
import { isFormEditLink, postingText } from './preview.js'

const props = defineProps({ job: { type: Object, required: true }, workspace: { type: Object, default: () => ({}) }, linksRevision: { type: Number, default: 0 } })
const emit = defineEmits(['updated'])
const platform = ref('blogger')
const preview = ref(null)
const googleForm = ref('')
const applicationOrigin = ref('')
const question = ref('')
const detectedForm = ref(null)
const busy = ref(false)
const detecting = ref(false)
const error = ref('')
const notice = ref('')
const loadedFor = ref('')
let stopped = false
let previewSequence = 0
let formSequence = 0

const approved = computed(() => props.job.approved_version != null && props.job.approved_version === props.job.current_version)
const posted = computed(() => (props.workspace.postings || []).find(post => post.platform === platform.value && post.version === props.job.current_version && post.status === 'succeeded'))
const pendingPost = computed(() => (props.workspace.postings || []).some(post => post.platform === platform.value && post.version === props.job.current_version && ['queued', 'running', 'retry_wait', 'uncertain'].includes(post.status)))
const linksDirty = computed(() => preview.value && (googleForm.value.trim() !== (preview.value.google_form_url || '') || applicationOrigin.value.trim().replace(/\/$/, '') !== (preview.value.application_base_url || '')))
const draft = computed(() => {
  if (!preview.value) return null
  if (!linksDirty.value) return preview.value
  const origin = applicationOrigin.value.trim().replace(/\/+$/, '') || preview.value.default_origin || preview.value.effective_origin
  const form = isFormEditLink(googleForm.value) ? detectedForm.value?.responder_url || '' : googleForm.value.trim()
  const output = postingText(props.job, platform.value, origin + '/apply?job=' + props.job.id, form)
  return { ...preview.value, ...output, google_form_url: form, application_url: origin + '/apply?job=' + props.job.id }
})
const publishBlocked = computed(() => busy.value || !approved.value || props.job.intake_status !== 'open' || !preview.value?.configured || linksDirty.value || draft.value?.tooLong || !!posted.value || pendingPost.value)

function detectAddress() { applicationOrigin.value = window.location.origin }

async function loadPreview() {
  const sequence = ++previewSequence
  try {
    const result = await request('/jobs/' + props.job.id + '/posting-preview?platform=' + platform.value)
    if (stopped || sequence !== previewSequence) return
    preview.value = result
    if (loadedFor.value !== props.job.id) {
      googleForm.value = result.google_form_url || ''
      applicationOrigin.value = result.application_base_url || ''
      loadedFor.value = props.job.id
    }
  } catch (exception) { if (!stopped && sequence === previewSequence) error.value = exception.message }
}

async function run(action, extra = {}) {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const result = await request('/jobs/' + props.job.id + '/workspace/action', { method: 'POST', timeoutMs: 65000, body: JSON.stringify({ action, base_version: props.job.current_version, ...extra }) })
    notice.value = result.message
    emit('updated', props.job.id)
  } catch (exception) { error.value = exception.message }
  finally { busy.value = false }
}

async function saveLinks() {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    const result = await request('/jobs/' + props.job.id + '/workspace/action', { method: 'POST', timeoutMs: 65000, body: JSON.stringify({
      action: 'save_application_links', base_version: props.job.current_version,
      google_form_url: googleForm.value, application_base_url: applicationOrigin.value,
      ...(question.value ? { cv_upload_question_id: question.value } : {})
    }) })
    googleForm.value = result.result.google_form_url || ''
    applicationOrigin.value = result.result.application_base_url || ''
    await loadPreview()
    notice.value = result.message
    emit('updated', props.job.id)
  } catch (exception) { error.value = exception.message }
  finally { busy.value = false }
}

async function detectForm(value, sequence) {
  detecting.value = true
  try {
    const result = await request('/jobs/' + props.job.id + '/google-form/discover', { method: 'POST', body: JSON.stringify({ base_version: props.job.current_version, form_url: value }) })
    if (stopped || sequence !== formSequence) return
    detectedForm.value = result
    const available = result.questions.filter(item => item.available)
    if (available.length === 1) question.value = available[0].question_id
  } catch (exception) { if (!stopped && sequence === formSequence) error.value = exception.message }
  finally { if (sequence === formSequence) detecting.value = false }
}

watch(googleForm, value => {
  const sequence = ++formSequence
  detectedForm.value = null
  question.value = ''
  if (isFormEditLink(value)) setTimeout(() => { if (!stopped && sequence === formSequence) detectForm(value, sequence) }, 450)
})
watch(platform, loadPreview)
watch(() => props.linksRevision, () => { loadedFor.value = ''; loadPreview() })
watch(() => [props.job.id, props.job.current_version], ([id], previous) => {
  if (id !== previous?.[0]) loadedFor.value = ''
  loadPreview()
}, { immediate: true })
onUnmounted(() => { stopped = true; previewSequence++; formSequence++ })
</script>

<template>
  <section id="publishing" class="panel workspace-publishing" aria-labelledby="publishing-heading">
    <div class="workspace-section-title"><h2 id="publishing-heading">Applications &amp; publishing</h2><span class="pill">{{ job.intake_status }}</span></div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <div class="workspace-publish-actions">
      <button v-if="job.intake_status !== 'open'" :disabled="busy || !approved" @click="run('open_applications')">Open applications</button>
      <button v-else class="secondary" :disabled="busy" @click="run('close_applications')">Close applications</button>
      <select v-model="platform" aria-label="Publishing platform"><option value="blogger">Blogger</option><option value="bluesky">Bluesky</option></select>
      <button :disabled="publishBlocked" @click="run('publish_application', { platform })">Publish</button>
      <a v-if="posted?.post_url" :href="posted.post_url" target="_blank" rel="noopener noreferrer">View post ↗</a>
      <button v-for="post in (workspace.postings || []).filter(item => item.version === job.current_version && ['failed', 'uncertain'].includes(item.status))" :key="post.id" class="text-button" :disabled="busy" @click="run('retry_publication', { posting_id: post.id })">Retry {{ post.platform }}</button>
    </div>
    <p v-if="!approved" class="muted field-help">Save score weights and approve this JD first.</p>
    <p v-else-if="!preview?.configured" class="muted field-help">Configure {{ platform }} credentials on the server to publish.</p>
    <p v-else-if="linksDirty" class="muted field-help">Save the changed links before publishing.</p>
    <div class="workspace-link-line">
      <span>Live link: <a v-if="workspace.public_link?.url" :href="workspace.public_link.url" target="_blank" rel="noopener noreferrer">{{ workspace.public_link.url }}</a><span v-else>{{ workspace.public_link?.status || 'stopped' }}</span></span>
      <button class="text-button" :disabled="busy || ['running', 'disabled'].includes(workspace.public_link?.status)" @click="run('start_live_tunnel')">Start live link</button>
    </div>
    <details class="workspace-publish-details">
      <summary>Links &amp; preview</summary>
      <form @submit.prevent="saveLinks">
        <label for="workspace-form-url">Google Form link</label>
        <input id="workspace-form-url" v-model="googleForm" type="url" maxlength="500" placeholder="Optional">
        <select v-if="detectedForm?.questions?.length > 1" v-model="question" aria-label="CV upload question"><option value="">Choose CV upload question</option><option v-for="item in detectedForm.questions" :key="item.question_id" :value="item.question_id" :disabled="!item.available">{{ item.title }}</option></select>
        <label for="workspace-origin">Application address</label>
        <div class="workspace-inline-form"><input id="workspace-origin" v-model="applicationOrigin" type="url" maxlength="200" :placeholder="preview?.effective_origin || 'Application address'"><button type="button" class="text-button" @click="detectAddress">Use this address</button></div>
        <button :disabled="busy || detecting || (isFormEditLink(googleForm) && !question)">Save links</button>
      </form>
      <label for="workspace-post-preview">Post preview</label>
      <textarea id="workspace-post-preview" :value="draft?.text || ''" readonly rows="7"></textarea>
    </details>
  </section>
</template>
