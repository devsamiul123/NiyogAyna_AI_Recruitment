<script setup>
import { computed, onUnmounted, ref, useId, watch } from 'vue'
import { request } from '../../services/api.js'
import { useInvitations } from '../../composables/useInvitations.js'

const props = defineProps({
  jobId: { type: String, required: true },
  jobTitle: { type: String, required: true },
  candidates: { type: Array, default: () => [] },
  stale: { type: Boolean, default: false },
})
const emit = defineEmits(['contact-saved'])
const editors = ref({})
let stopped = false
const mail = useInvitations()
const { data, error, notice, busy, loading } = mail
const selected = ref([])
const time = ref('')
const meeting = ref('')
const message = ref('')
const reviewed = ref(false)
const offset = ref(0)
const formId = useId()
const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone
const editableCandidates = computed(() => props.candidates.filter(
  (candidate) => !candidate.stale && !data.value.reserved_cv_ids.includes(candidate.cv_id),
))
const available = computed(() => editableCandidates.value.filter((candidate) => candidate.contact.email))
const recipients = computed(() => available.value.filter((candidate) => selected.value.includes(candidate.id)))
const timeError = computed(() => {
  if (!time.value) return 'Choose an interview date and time.'
  return new Date(time.value).getTime() > Date.now() ? '' : 'Choose a future interview date and time.'
})
const meetingError = computed(() => {
  const value = meeting.value.trim()
  if (!value) return 'Add an HTTP or HTTPS interview link.'
  if (/[\x00-\x20\x7f\\]/.test(value)) return 'Enter a valid HTTP or HTTPS interview link.'
  try {
    const url = new URL(value)
    if (!['http:', 'https:'].includes(url.protocol)) return 'Use an HTTP or HTTPS interview link.'
    if (!url.hostname || url.username || url.password || url.port === '0') return 'Enter a valid HTTP or HTTPS interview link without embedded login details.'
    return ''
  } catch {
    return 'Enter a valid HTTP or HTTPS interview link.'
  }
})
const disabledReason = computed(() => {
  if (loading.value) return 'Wait for invitation settings to load.'
  if (!data.value.configured) return 'Email delivery is unavailable. Configure SMTP before sending.'
  if (props.stale) return 'Reload current approved scores before inviting candidates.'
  if (Object.keys(editors.value).length) return 'Save or cancel email changes before sending invitations.'
  if (!recipients.value.length) return 'Select at least one candidate.'
  if (timeError.value) return timeError.value
  if (meetingError.value) return meetingError.value
  if (!reviewed.value) return 'Confirm that you reviewed the selected recipients and interview details.'
  return ''
})
const valid = computed(() => !disabledReason.value)
const previewTime = computed(() => time.value && Number.isFinite(new Date(time.value).getTime())
  ? new Date(time.value).toISOString().slice(0, 16).replace('T', ' ') + ' UTC' : '')
function validEmail(value) {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value.trim())
}
function editEmail(candidate) {
  if (busy.value) return
  reviewed.value = false
  editors.value[candidate.cv_id] = { email: candidate.contact.email || '', error: '', saving: false }
}
function cancelEmail(candidate) {
  delete editors.value[candidate.cv_id]
  reviewed.value = false
}
async function saveEmail(candidate) {
  const editor = editors.value[candidate.cv_id]
  if (!editor || editor.saving || busy.value) return
  if (!validEmail(editor.email)) {
    editor.error = 'Enter one valid email address.'
    return
  }
  const jobId = props.jobId
  editor.saving = true
  editor.error = ''
  reviewed.value = false
  try {
    const contact = await request('/screening/jobs/' + jobId + '/files/' + candidate.cv_id + '/contact', {
      method: 'PATCH',
      body: JSON.stringify({ email: editor.email.trim() }),
    })
    if (stopped || jobId !== props.jobId || editors.value[candidate.cv_id] !== editor) return
    emit('contact-saved', candidate.cv_id, contact)
    delete editors.value[candidate.cv_id]
  } catch (exception) {
    if (!stopped && jobId === props.jobId && editors.value[candidate.cv_id] === editor) editor.error = exception.message
  } finally {
    editor.saving = false
  }
}
function toggle(candidate) {
  reviewed.value = false
  selected.value = selected.value.includes(candidate.id)
    ? selected.value.filter((id) => id !== candidate.id)
    : [...selected.value, candidate.id].slice(0, 50)
}
async function send() {
  if (!valid.value || busy.value) return
  const sent = await mail.send({
    score_ids: recipients.value.map((candidate) => candidate.id),
    scheduled_at: new Date(time.value).toISOString(),
    meeting_url: meeting.value.trim(),
    message: message.value.trim(),
    contacts_reviewed: reviewed.value,
  })
  if (sent) {
    selected.value = []
    reviewed.value = false
  }
}
async function page(direction) {
  offset.value += direction * 25
  await mail.page(offset.value)
}
watch(() => props.jobId, (id) => {
  selected.value = []
  editors.value = {}
  time.value = meeting.value = message.value = ''
  reviewed.value = false
  offset.value = 0
  mail.load(id)
}, { immediate: true })
watch(() => editableCandidates.value.map((row) => row.id + ':' + row.contact.email).join('|'), () => {
  selected.value = selected.value.filter((id) => available.value.some((row) => row.id === id))
  for (const cvId of Object.keys(editors.value)) {
    if (!editableCandidates.value.some((row) => row.cv_id === cvId)) delete editors.value[cvId]
  }
  reviewed.value = false
})
watch(() => props.stale, () => {
  editors.value = {}
  selected.value = []
  reviewed.value = false
})
onUnmounted(() => {
  stopped = true
  mail.stop()
})
</script>

<template>
  <section class="panel invitation-panel">
    <h2>Interview invitations</h2>
    <p class="scr-caption">Choose scored candidates from the current ranking, review their emails and set the interview details.</p>
    <p v-if="loading" role="status">Loading invitations…</p>
    <p v-else-if="!data.configured" class="notice">Email delivery is unavailable. Configure the server’s SMTP sender and TLS connection to send invitations.</p>
    <p v-if="stale" class="notice">Reload current approved scores before inviting candidates.</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <p v-if="notice" class="notice success" role="status">{{ notice }}</p>
    <div v-if="editableCandidates.length && !stale" class="invitation-recipients">
      <div v-for="candidate in editableCandidates" :key="candidate.id" class="invitation-candidate">
        <div class="invitation-candidate-heading">
          <label>
            <input type="checkbox" :checked="selected.includes(candidate.id)" :disabled="busy || !candidate.contact.email || (selected.length >= 50 && !selected.includes(candidate.id))" @change="toggle(candidate)" />
            <span>{{ candidate.contact.name || candidate.filename }} <small>{{ candidate.contact.email || 'Email missing · add an address before selecting' }}</small><small>{{ candidate.filename }}</small></span>
          </label>
          <button v-if="!editors[candidate.cv_id]" type="button" class="secondary" :disabled="busy" :aria-label="'Edit email for ' + (candidate.contact.name || candidate.filename)" @click="editEmail(candidate)">Edit email</button>
        </div>
        <form v-if="editors[candidate.cv_id]" class="invitation-email-editor" @submit.prevent="saveEmail(candidate)">
          <label :for="formId + '-email-' + candidate.cv_id">Recipient email for {{ candidate.contact.name || candidate.filename }}</label>
          <input :id="formId + '-email-' + candidate.cv_id" v-model="editors[candidate.cv_id].email" type="email" required maxlength="320" :disabled="editors[candidate.cv_id].saving" :aria-describedby="editors[candidate.cv_id].error ? formId + '-email-error-' + candidate.cv_id : undefined" />
          <p v-if="editors[candidate.cv_id].error" :id="formId + '-email-error-' + candidate.cv_id" class="notice error" role="alert">{{ editors[candidate.cv_id].error }}</p>
          <div class="actions">
            <button type="submit" :disabled="busy || editors[candidate.cv_id].saving">{{ editors[candidate.cv_id].saving ? 'Saving…' : 'Save email' }}</button>
            <button type="button" class="secondary" :disabled="editors[candidate.cv_id].saving" @click="cancelEmail(candidate)">Cancel</button>
          </div>
        </form>
      </div>
    </div>
    <p v-else class="scr-caption">No candidates on this ranking page are ready for a new invitation. Check delivery history below.</p>
    <form v-if="recipients.length" class="stack" @submit.prevent="send">
      <label>Interview date and time ({{ timezone }})
        <input v-model="time" type="datetime-local" required :disabled="busy" :aria-invalid="Boolean(time && timeError)" :aria-describedby="time && timeError ? formId + '-time-error' : undefined" />
      </label>
      <p v-if="time && timeError" :id="formId + '-time-error'" class="notice error" role="status">{{ timeError }}</p>
      <label>Interview link (HTTP or HTTPS)
        <input v-model="meeting" type="url" required maxlength="2000" placeholder="http://localhost:8080/…" :disabled="busy" :aria-invalid="Boolean(meeting && meetingError)" :aria-describedby="meeting && meetingError ? formId + '-meeting-error' : undefined" />
      </label>
      <p v-if="meeting && meetingError" :id="formId + '-meeting-error'" class="notice error" role="status">{{ meetingError }}</p>
      <label>Additional instructions
        <textarea v-model="message" maxlength="2000" rows="3" :disabled="busy"></textarea>
      </label>
      <div class="invitation-preview">
        <strong>Email preview · {{ recipients.length }} separate invitations</strong>
        <p>Subject: Interview invitation: {{ jobTitle }}</p>
        <p>Hello {{ recipients[0]?.contact.name || 'Candidate' }},</p>
        <p>You are invited to interview for {{ jobTitle }}.</p>
        <p v-if="message" class="preserve-lines">{{ message }}</p>
        <p>Interview time: {{ previewTime || 'Choose a date and time' }}</p>
        <p>Meeting link: {{ meeting || 'Add a meeting link' }}</p>
        <p>Please use the meeting link at the scheduled time.</p>
        <p>Recruitment team</p>
      </div>
      <label class="invitation-confirm">
        <input v-model="reviewed" type="checkbox" :disabled="busy" />
        I reviewed the selected recipients and interview details.
      </label>
      <p v-if="disabledReason" :id="formId + '-send-reason'" class="scr-caption" role="status">{{ disabledReason }}</p>
      <button :disabled="busy || !valid" :title="disabledReason" :aria-describedby="disabledReason ? formId + '-send-reason' : undefined">{{ busy ? 'Please wait…' : 'Send interview invitations' }}</button>
    </form>
    <h3>Delivery history</h3>
    <p class="scr-caption">Sent means accepted by the mail server. Check the mail server for uncertain deliveries before contacting the candidate again.</p>
    <p v-if="!data.invitations.length" class="scr-caption">No invitations yet.</p>
    <article v-for="invitation in data.invitations" :key="invitation.id" class="invitation-history">
      <div><strong>{{ invitation.candidate_name || invitation.recipient }}</strong><span class="pill">{{ invitation.status }}</span></div>
      <p>{{ invitation.recipient }} · {{ new Date(invitation.scheduled_at).toLocaleString() }} · v{{ invitation.job_version }}</p>
      <a :href="invitation.meeting_url" target="_blank" rel="noopener noreferrer">Meeting link</a>
      <p v-if="invitation.error_message" class="notice error">{{ invitation.error_message }}</p>
      <button v-if="invitation.status === 'queued'" class="secondary" :disabled="busy" @click="mail.cancelInvitation(invitation.id)">Cancel</button>
      <button v-if="invitation.status === 'failed' && invitation.attempts < 3" class="secondary" :disabled="busy || !data.configured" @click="mail.retry(invitation.id)">Retry delivery</button>
    </article>
    <div v-if="data.total > 25 || offset" class="scr-pagination">
      <button class="secondary" :disabled="busy || !offset" @click="page(-1)">Previous</button>
      <span>{{ offset + 1 }}–{{ Math.min(offset + 25, data.total) }} of {{ data.total }}</span>
      <button class="secondary" :disabled="busy || offset + 25 >= data.total" @click="page(1)">Next</button>
    </div>
  </section>
</template>

<style scoped>
.invitation-panel { margin-top: 1rem; }
.invitation-recipients { display: grid; gap: .65rem; margin: 1rem 0; }
.invitation-recipients label, .invitation-confirm { display: flex; align-items: flex-start; gap: .65rem; }
.invitation-recipients input[type="checkbox"], .invitation-confirm input { width: auto; margin-top: .25rem; }
.invitation-candidate { border-bottom: 1px solid #d8e2ef; padding: .65rem 0; }
.invitation-candidate-heading { display: flex; justify-content: space-between; align-items: center; gap: .75rem; flex-wrap: wrap; }
.invitation-email-editor { display: grid; gap: .5rem; margin-top: .75rem; }
.invitation-recipients small { display: block; color: #52647a; overflow-wrap: anywhere; }
.invitation-preview { border: 1px solid #d8e2ef; border-radius: .5rem; background: #f8fafc; padding: .9rem; overflow-wrap: anywhere; }
.preserve-lines { white-space: pre-wrap; }
.invitation-history { padding: 1rem 0; border-bottom: 1px solid #d8e2ef; overflow-wrap: anywhere; }
.invitation-history > div { display: flex; justify-content: space-between; gap: .5rem; flex-wrap: wrap; }
</style>
