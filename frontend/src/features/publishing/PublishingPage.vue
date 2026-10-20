<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { request } from '../../services/api'
const route = useRoute()
const job = ref(null)
const platform = ref('blogger')
const preview = ref(null)
const postings = ref([])
const applications = ref([])
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const notice = ref('')
const googleForm = ref('')
const applicationOrigin = ref('')
const linksLoaded = ref(false)
const approved = computed(() => job.value?.approved_version != null && job.value.approved_version === job.value.current_version)
const publishedPost = computed(() => postings.value.find(post => post.platform === platform.value && post.version === job.value?.current_version && post.status === 'succeeded'))
const publishBlockers = computed(() => {
  const reasons = []
  if (!approved.value) reasons.push(job.value?.score_weights ? 'Approve the latest saved JD in Score weights.' : 'Save score weights and approve the latest saved JD in Score weights.')
  if (job.value?.intake_status !== 'open') reasons.push('Click Open applications after approval.')
  if (preview.value && !preview.value.configured) reasons.push('Configure ' + (platform.value === 'blogger' ? 'Blogger' : 'Bluesky') + ' credentials and recreate the backend and worker services.')
  return reasons
})
const publishDisabled = computed(() => busy.value || publishBlockers.value.length > 0)
const publishingHelp = computed(() => publishedPost.value ? 'This JD version is already published to ' + (platform.value === 'blogger' ? 'Blogger' : 'Bluesky') + '.' : busy.value ? 'A publishing action is in progress.' : publishBlockers.value.length ? publishBlockers.value.join(' ') : 'Ready to publish to ' + (platform.value === 'blogger' ? 'Blogger' : 'Bluesky') + '.')
let stopped = false
let previewRequest = 0
let refreshRequest = 0
let timer
const prefix = '/jobs/' + route.params.jobId

async function loadPreview() {
  const sequence = ++previewRequest
  preview.value = null
  try {
    const value = await request(prefix + '/posting-preview?platform=' + platform.value)
    if (!stopped && sequence === previewRequest) {
      preview.value = value
      if (!linksLoaded.value) {
        googleForm.value = value.google_form_url || ''
        applicationOrigin.value = value.application_base_url || ''
        linksLoaded.value = true
      }
    }
  } catch (exception) {
    if (!stopped && sequence === previewRequest) error.value = exception.message
  }
}
async function refresh() {
  const sequence = ++refreshRequest
  try {
    const [saved, history, submissions] = await Promise.all([request(prefix), request(prefix + '/postings?limit=100'), request(prefix + '/applications?limit=100')])
    if (stopped || sequence !== refreshRequest) return
    const changed = job.value?.current_version !== saved.current_version
    job.value = saved
    postings.value = history
    applications.value = submissions
    if (changed) await loadPreview()
  } catch (exception) {
    if (!stopped && sequence === refreshRequest) error.value = exception.message
  } finally {
    if (!stopped && sequence === refreshRequest) loading.value = false
  }
}
async function action(path, body, method = 'POST') {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await request(prefix + path, { method, body: JSON.stringify(body) })
    await refresh()
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally { busy.value = false }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(preview.value.text)
    notice.value = 'Post copied. Copying does not publish it or change posting status.'
  } catch { notice.value = 'Select and copy the post text below.' }
}
function detectAddress() {
  applicationOrigin.value = window.location.origin
}
async function saveLinks() {
  if (busy.value) return
  busy.value = true
  error.value = notice.value = ''
  try {
    await request(prefix + '/application-links', { method: 'PUT', body: JSON.stringify({
      base_version: job.value.current_version, google_form_url: googleForm.value, application_base_url: applicationOrigin.value
    }) })
    await loadPreview()
    if (!stopped) notice.value = 'Application links saved for future posts. Existing published posts keep their original links.'
  } catch (exception) {
    if (!stopped) error.value = exception.message
  } finally { busy.value = false }
}
watch(platform, loadPreview)
onMounted(async () => {
  await refresh()
  if (!stopped) timer = setInterval(refresh, 3000)
})
onUnmounted(() => { stopped = true; previewRequest++; refreshRequest++; clearInterval(timer) })
</script>

<template>
  <header class="page-header"><RouterLink :to="'/jobs/' + route.params.jobId" class="jobs-back">← Back to job description</RouterLink><p class="eyebrow">JOB PUBLISHING</p><h1>{{ job?.title || 'Publish a job' }}</h1><p class="muted">Open applications, preview your post and publish to Blogger or Bluesky.</p></header>
  <p v-if="loading" role="status" class="notice">Loading publishing details…</p>
  <p v-if="error" role="alert" class="notice error">{{ error }}</p>
  <p v-if="notice" role="status" class="notice">{{ notice }}</p>
  <div v-if="job" class="publishing-layout">
    <section class="panel">
      <div class="model-heading"><h2>Application intake</h2><span class="pill">{{ job.intake_status }}</span></div>
      <p class="muted">Candidates can browse and apply only while intake is open. Editing the JD or changing weights closes intake and requires renewed approval.</p>
      <p v-if="!approved" class="notice">Approve the current JD and score weights before opening applications or publishing. <RouterLink :to="prefix + '/weights'">Review score weights</RouterLink></p>
      <div class="actions">
        <button :disabled="busy || !approved || job.intake_status === 'open'" @click="action('/intake', { status: 'open', base_version: job.current_version }, 'PUT')">Open applications</button>
        <button class="secondary" :disabled="busy || job.intake_status !== 'open'" @click="action('/intake', { status: 'closed', base_version: job.current_version }, 'PUT')">Close applications</button>
      </div>
      <h2 class="section-heading">Application links</h2>
      <form @submit.prevent="saveLinks">
        <label for="google-form-url">Google Form link (optional)</label>
        <input id="google-form-url" v-model="googleForm" type="url" maxlength="500" placeholder="https://forms.gle/…" :disabled="busy" />
        <p class="muted field-help">Added alongside the system application link. To import uploaded CVs, connect the form?s upload folder in Applied Jobs.</p>
        <label for="application-origin">Application address</label>
        <input id="application-origin" v-model="applicationOrigin" type="url" maxlength="200" :placeholder="preview?.effective_origin || 'http://192.168.1.10:8080'" :disabled="busy" />
        <p class="muted field-help">Leave blank to use APPLICATION_BASE_URL. Detect the address from this browser or enter the address candidates can reach. Detect again after moving PCs or changing networks.</p>
        <div class="actions"><button type="button" class="secondary" :disabled="busy" @click="detectAddress">Detect current address</button><button :disabled="busy || !linksLoaded">Save application links</button></div>
      </form>
      <h2 class="section-heading">Prepare your post</h2>
      <label for="posting-platform">Platform</label>
      <select id="posting-platform" v-model="platform" :disabled="busy"><option value="blogger">Blogger · Full job description</option><option value="bluesky">Bluesky · Title and application link</option></select>
      <template v-if="preview">
        <p class="muted field-help">{{ platform === 'blogger' ? 'The complete description is published with the application link at the end.' : 'Title and application link only, within 300 characters.' }}</p>
        <label for="posting-text">Post preview</label><textarea id="posting-text" :value="preview.text" readonly rows="14" class="posting-preview"></textarea>
        <p v-if="preview.character_limit" class="muted field-help">{{ preview.character_count }}/{{ preview.character_limit }} characters</p>
        <p class="muted field-help">Application link: <a :href="preview.application_url" target="_blank" rel="noopener noreferrer">{{ preview.application_url }}</a></p>
        <p v-if="preview.google_form_url" class="muted field-help">Google Form: <a :href="preview.google_form_url" target="_blank" rel="noopener noreferrer">{{ preview.google_form_url }}</a></p>
        <p v-if="!preview.configured" class="notice">Server credentials for this platform are not configured. You can copy the post for manual publication.</p>
        <p id="publishing-requirements" :class="publishBlockers.length ? 'notice' : 'muted field-help'" role="status" aria-live="polite">{{ publishingHelp }}</p>
        <div class="actions">
          <template v-if="publishedPost"><span class="pill" role="status">Published · Version {{ publishedPost.version }}</span><a v-if="publishedPost.post_url" :href="publishedPost.post_url" class="button secondary" target="_blank" rel="noopener noreferrer">View published post ↗</a></template>
          <button v-else :disabled="publishDisabled" :title="publishingHelp" aria-describedby="publishing-requirements" @click="action('/publish', { platform, base_version: job.current_version })">{{ busy ? 'Working…' : 'Publish to ' + (platform === 'blogger' ? 'Blogger' : 'Bluesky') }}</button>
          <button class="secondary" :disabled="!approved" @click="copy">Copy post</button>
        </div>
      </template>
    </section>
    <aside class="panel">
      <h2>Posting history</h2><p class="muted field-help">Newest first. External posts are separate from application intake.</p>
      <p v-if="!postings.length" class="empty">No publication requests yet.</p>
      <article v-for="post in postings" :key="post.id" class="record">
        <strong>{{ post.platform === 'blogger' ? 'Blogger' : 'Bluesky' }} · Version {{ post.version }}</strong>
        <p><span class="pill">{{ post.status.replaceAll('_', ' ') }}</span> <span v-if="post.outdated" class="text-error">Outdated JD</span></p>
        <p class="muted field-help">{{ new Date(post.created_at).toLocaleString() }} · Attempts {{ post.attempts }}/{{ post.max_attempts }}</p>
        <a v-if="post.post_url" :href="post.post_url" target="_blank" rel="noopener noreferrer">View published post ↗</a>
        <p v-if="post.error_message" class="text-error">{{ post.error_message }}</p>
        <p v-if="post.status === 'uncertain'" class="muted field-help">The platform may already have the post. Reconcile checks the original request before any new publication.</p>
        <button v-if="['failed', 'uncertain'].includes(post.status)" class="secondary" :disabled="busy || (post.status !== 'uncertain' && (post.outdated || !approved || job.intake_status !== 'open'))" @click="action('/postings/' + post.id + '/retry', {})">{{ post.status === 'uncertain' ? 'Reconcile publication' : 'Retry publication' }}</button>
      </article>
      <h2 class="section-heading">Candidate applications</h2>
      <p v-if="!applications.length" class="empty">No applications yet.</p>
      <article v-for="application in applications" :key="application.id" class="record">
        <strong>{{ application.candidate_name }}</strong><p class="muted field-help">{{ application.status.replaceAll('_', ' ') }} · {{ new Date(application.created_at).toLocaleString() }}</p>
        <a v-if="application.cv" :href="'/api/v1' + prefix + '/applications/' + application.id + '/cv'">Download CV · {{ application.cv.filename }}</a>
      </article>
    </aside>
  </div>
</template>
