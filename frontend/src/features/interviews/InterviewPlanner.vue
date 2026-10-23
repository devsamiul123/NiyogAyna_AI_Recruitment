<script setup>
import { computed, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import OfficeDatePicker from './OfficeDatePicker.vue'
import { request } from '../../services/api.js'
import { useInvitations } from '../../composables/useInvitations.js'

const props = defineProps({
  jobId: { type: String, required: true },
  jobTitle: { type: String, required: true },
  candidates: { type: Array, default: () => [] },
  stale: { type: Boolean, default: false },
  manualCandidates: { type: Array, default: () => [] },
  sessions: { type: Array, default: () => [] },
  catalogLoading: Boolean,
})
const emit = defineEmits(['contact-saved', 'scheduled', 'busy-change'])
const editors = ref({})
let stopped = false
const mail = useInvitations()
const { data, error, notice, busy: mailBusy, loading } = mail
defineExpose({ refreshHistory: mail.refresh })
const saving = ref(false)
const busy = computed(() => mailBusy.value || saving.value)
const sendEmail = ref(true)
const manualSelected = ref([])
const interval = ref(30)
const candidateQuery = ref('')
const selected = ref([])
const time = ref('')
const defaultMeeting = (globalThis.location?.origin || 'http://localhost:8080') + '/candidate/interviews'
const meeting = ref(defaultMeeting)
const message = ref('')
const reviewed = ref(false)
watch(() => data.value.default_meeting_url, (value, previous) => {
  if (value && (!meeting.value || meeting.value === defaultMeeting || meeting.value === previous)) meeting.value = value
})
const offset = ref(0)
const formId = useId()
const calendar = ref(null), calendarError = ref(''), slots = ref([]), previewError = ref(''), previewLoading = ref(false)
const calendarLoading = ref(false)
let previewVersion = 0
const timezone = computed(() => calendar.value?.settings.enabled ? calendar.value.settings.timezone : Intl.DateTimeFormat().resolvedOptions().timeZone)
async function loadCalendar() {
  if (calendarLoading.value) return
  calendarLoading.value = true
  calendarError.value = ''
  calendar.value = null
  try {
    const value = await request('/scheduling/calendar')
    if (!value?.settings || typeof value.settings.enabled !== 'boolean') throw new Error('Office calendar could not be loaded. Refresh this page.')
    if (!stopped) calendar.value = value
  }
  catch (exception) { calendarError.value = exception.message }
  finally { calendarLoading.value = false }
}
onMounted(loadCalendar)
const editableCandidates = computed(() => props.candidates.filter(
  (candidate) => !candidate.stale && !data.value.reserved_cv_ids.includes(candidate.cv_id),
))
const visibleCandidates = computed(() => editableCandidates.value.filter(candidate =>
  [candidate.contact.name, candidate.contact.email, candidate.filename].some(value => value?.toLowerCase().includes(candidateQuery.value.toLowerCase()))
))
const existingAppointments = computed(() => new Map(props.sessions.filter(row => row.status === 'scheduled' && row.cv_id).map(row => [row.cv_id, row])))
function selectVisible() {
  selected.value = visibleCandidates.value.filter(candidate => candidate.contact.email).slice(0, 50).map(candidate => candidate.id)
  reviewed.value = false
}
const available = computed(() => editableCandidates.value.filter((candidate) => candidate.contact.email))
const recipients = computed(() => available.value.filter((candidate) => selected.value.includes(candidate.id)))
const timeError = computed(() => {
  if (!time.value) return 'Choose an interview date and time.'
  if (calendar.value?.settings.enabled) return previewError.value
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
  if (calendarLoading.value) return 'Loading office calendar.'
  if (calendarError.value) return calendarError.value
  if (!calendar.value) return 'Loading office calendar.'
  if (previewLoading.value) return 'Checking office slots.'
  if (calendar.value.settings.enabled && !slots.value.length) return previewError.value || 'Choose a start time to preview available slots.'
  if (loading.value) return 'Wait for invitation settings to load.'
  if (props.catalogLoading) return 'Wait for candidates to load.'
  if (sendEmail.value && !data.value.configured) return 'Email delivery is unavailable. Configure SMTP before sending.'
  if (sendEmail.value && props.stale) return 'Reload current approved scores before inviting candidates.'
  if (Object.keys(editors.value).length) return 'Save or cancel email changes before sending invitations.'
  if (!(sendEmail.value ? recipients.value.length : manualSelected.value.length)) return 'Select at least one candidate.'
  if (!Number.isInteger(interval.value) || interval.value < 5 || interval.value > 240) return 'Use 5-240 minutes between interview starts.'
  if (timeError.value) return timeError.value
  if (sendEmail.value && meetingError.value) return meetingError.value
  if (sendEmail.value && !reviewed.value) return 'Confirm that you reviewed the selected recipients and interview details.'
  return ''
})
const valid = computed(() => !disabledReason.value)
const previewTime = computed(() => {
  const first = calendar.value?.settings.enabled ? slots.value[0]?.start : time.value
  return first && Number.isFinite(new Date(first).getTime()) ? new Date(first).toISOString().slice(0, 16).replace('T', ' ') + ' UTC' : ''
})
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
  if (sendEmail.value) {
    const sent = await mail.send({
      score_ids: recipients.value.map(candidate => candidate.id),
      scheduled_at: scheduleStart(), interval_minutes: interval.value, calendar_version: calendar.value.version,
      meeting_url: meeting.value.trim(), message: message.value.trim(), contacts_reviewed: reviewed.value,
    })
    if (sent && !stopped) {
      selected.value = []
      reviewed.value = false
      emit('scheduled')
    }
    return
  }
  saving.value = true
  error.value = notice.value = ''
  const jobId = props.jobId
  try {
    await request('/interview-sessions/bulk', {
      method: 'POST', body: JSON.stringify({ job_id: jobId, candidate_ids: props.manualCandidates.filter(row => manualSelected.value.includes(row.id)).map(row => row.id),
        scheduled_at: scheduleStart(), interval_minutes: interval.value, calendar_version: calendar.value.version }),
    })
    if (!stopped && jobId === props.jobId) {
      manualSelected.value = []
      notice.value = 'Interview sessions scheduled. No email was requested.'
      emit('scheduled')
    }
  } catch (exception) {
    if (!stopped && jobId === props.jobId) error.value = exception.message
  } finally {
    if (!stopped) saving.value = false
  }
}
const selectionCount = computed(() => sendEmail.value ? recipients.value.length : manualSelected.value.length)
const appointments = computed(() => {
  const rows = sendEmail.value ? recipients.value : props.manualCandidates.filter(row => manualSelected.value.includes(row.id))
  return rows.map((candidate, index) => ({
    id: candidate.id, name: candidate.contact?.name || candidate.full_name || candidate.filename,
    time: calendar.value?.settings.enabled ? (slots.value[index] ? new Date(slots.value[index].start).toLocaleString('en-GB', { timeZone: timezone.value }) : '') : time.value ? new Date(new Date(time.value).getTime() + index * interval.value * 60000).toLocaleString() : '',
  }))
})
function scheduleStart() {
  return calendar.value?.settings.enabled ? slots.value[0]?.start : new Date(time.value).toISOString()
}
watch([time, interval, selectionCount, calendar], async () => {
  const version = ++previewVersion
  slots.value = []
  previewError.value = ''
  previewLoading.value = false
  reviewed.value = false
  if (!calendar.value?.settings.enabled || !time.value || !selectionCount.value) return
  previewLoading.value = true
  try {
    const result = await request('/scheduling/preview', { method: 'POST', body: JSON.stringify({ local_start: time.value, count: selectionCount.value, interval_minutes: interval.value, calendar_version: calendar.value.version }) })
    if (!stopped && version === previewVersion) slots.value = result.appointments
  } catch (exception) {
    if (!stopped && version === previewVersion) previewError.value = exception.message
  } finally {
    if (!stopped && version === previewVersion) previewLoading.value = false
  }
})
watch(sendEmail, () => { selected.value = []; manualSelected.value = []; reviewed.value = false })
watch(() => props.manualCandidates, rows => {
  manualSelected.value = manualSelected.value.filter(id => rows.some(row => row.id === id))
})
watch([time, meeting, interval, message], () => { reviewed.value = false })
watch(busy, value => emit('busy-change', value), { immediate: true })
async function page(direction) {
  offset.value += direction * 25
  await mail.page(offset.value)
}
watch(() => props.jobId, (id) => {
  selected.value = []
  manualSelected.value = []
  editors.value = {}
  time.value = message.value = ''
  meeting.value = defaultMeeting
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
  previewVersion++
  mail.stop()
})
</script>

<template>
  <div class="interview-planner">
    <div class="interview-tools-grid">
    <section class="panel invitation-panel">
      <div class="compact-heading">
        <h2>Schedule &amp; invite</h2>
        <label class="compact-check"><input v-model="sendEmail" aria-label="Send invitation email" type="checkbox" :disabled="busy" /> Send invitation email</label>
      </div>
      <p class="scr-caption">Select candidates and a start time.</p>
      <p v-if="loading" role="status">Loading invitations…</p>
      <p v-else-if="sendEmail && !data.configured" class="notice">Email delivery is unavailable. Configure SMTP to send invitations, or turn off email to schedule sessions only.</p>
      <p v-if="sendEmail && stale" class="notice">Reload current approved scores before inviting candidates.</p>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-if="notice" class="notice success" role="status">{{ notice }}</p>
      <p v-if="calendarError" class="notice error" role="alert">{{ calendarError }}</p>
      <div class="compact-heading"><p class="scr-caption">{{ !calendar ? 'Office calendar is not loaded.' : calendar.settings.enabled ? 'Office calendar enabled · ' + calendar.settings.timezone : 'Office rules are not enabled; any future time is available.' }}</p><button type="button" class="text-button" :disabled="busy || calendarLoading" @click="loadCalendar">Reload office calendar</button></div>
      <div class="interview-schedule-grid">
      <div class="recipient-selection">
      <div v-if="sendEmail && editableCandidates.length && !stale">
        <div class="compact-heading">
          <label class="interview-recipient-search">Find candidate<input v-model="candidateQuery" type="search" placeholder="Name, email or CV" /></label>
          <span>{{ selected.length }} selected (maximum 50)</span>
          <button type="button" class="text-button" :disabled="busy || catalogLoading" @click="selectVisible">Select first 50</button>
          <button type="button" class="text-button" :disabled="busy" @click="selected = []; reviewed = false">Clear</button>
        </div>
        <div class="invitation-recipients">
        <div v-for="candidate in visibleCandidates" :key="candidate.id" class="invitation-candidate">
          <div class="invitation-candidate-heading">
            <label>
              <input type="checkbox" :checked="selected.includes(candidate.id)" :disabled="busy || !candidate.contact.email || (selected.length >= 50 && !selected.includes(candidate.id))" @change="toggle(candidate)" />
              <span>{{ candidate.contact.name || candidate.filename }} <small>{{ candidate.contact.email || 'Email missing · add an address before selecting' }}</small><small>{{ candidate.filename }}<template v-if="candidate.result"> · CV score {{ candidate.result.total_score.toFixed(1) }}/100</template></small>
                <small v-if="existingAppointments.get(candidate.cv_id)">Already scheduled: {{ new Date(existingAppointments.get(candidate.cv_id).scheduled_at).toLocaleString() }}. Use another time for a new round, or the same time to reuse this session.</small></span>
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
      </div>
      <div v-else-if="!sendEmail">
        <div class="compact-heading">
          <span>{{ manualSelected.length }} selected (maximum 50)</span>
          <button type="button" class="text-button" :disabled="busy || !manualCandidates.length" @click="manualSelected = manualCandidates.slice(0, 50).map(row => row.id)">Select first 50</button>
          <button type="button" class="text-button" :disabled="busy" @click="manualSelected = []">Clear</button>
        </div>
        <div class="interview-manual-candidates compact-selection">
        <label v-for="candidate in manualCandidates" :key="candidate.id" class="compact-check">
          <input v-model="manualSelected" type="checkbox" :value="candidate.id" :disabled="busy || (manualSelected.length >= 50 && !manualSelected.includes(candidate.id))" />
          {{ candidate.full_name }}<small v-if="!candidate.user_id">Account link needed</small>
        </label>
        <p v-if="!manualCandidates.length" class="scr-caption">No applications available for this job.</p>
        </div>
      </div>
      <p v-else class="scr-caption">No current scored candidates are ready for a new invitation. Score matching CVs first, or turn off email to schedule other applicants.</p>
      </div>
      <form v-if="selectionCount" class="stack interview-plan-form" @submit.prevent="send">
        <OfficeDatePicker v-if="calendar?.settings.enabled" v-model="time" :settings="calendar.settings" :disabled="busy" />
        <p v-if="calendar?.settings.enabled" class="muted">Appointments below adjust automatically around breaks, holidays and closing hours.</p>
        <label v-else>{{ selectionCount > 1 ? "First interview" : "Interview" }} date and time ({{ timezone }})
          <input v-model="time" type="datetime-local" required :disabled="busy" :aria-invalid="Boolean(time && timeError)" :aria-describedby="time && timeError ? formId + '-time-error' : undefined" />
        </label>
        <p v-if="time && timeError" :id="formId + '-time-error'" class="notice error" role="status">{{ timeError }}</p>
        <label>Interview duration / minutes between starts
          <input v-model.number="interval" type="number" min="5" max="240" required :disabled="busy" />
        </label>
        <label v-if="sendEmail">Interview link (HTTP or HTTPS)
          <input v-model="meeting" type="url" required maxlength="2000" placeholder="http://localhost:8080/…" :disabled="busy" :aria-invalid="Boolean(meeting && meetingError)" :aria-describedby="meeting && meetingError ? formId + '-meeting-error' : undefined" />
        </label>
        <p v-if="sendEmail && meeting && meetingError" :id="formId + '-meeting-error'" class="notice error" role="status">{{ meetingError }}</p>
        <label v-if="sendEmail">Additional instructions
          <textarea v-model="message" maxlength="2000" rows="2" :disabled="busy"></textarea>
        </label>
        <details v-if="sendEmail" class="invitation-preview">
          <summary>Email preview · {{ recipients.length }} separate invitations</summary>
          <p>Subject: Interview invitation: {{ jobTitle }}</p>
          <p>Hello {{ recipients[0]?.contact.name || 'Candidate' }},</p>
          <p>You are invited to interview for {{ jobTitle }}.</p>
          <p v-if="message" class="preserve-lines">{{ message }}</p>
          <p>Interview time: {{ previewTime || 'Choose a date and time' }}</p>
          <p>Meeting link: {{ meeting || 'Add a meeting link' }}</p>
          <p>Please use the meeting link at the scheduled time.</p>
          <p>Recruitment team</p>
          <p class="scr-caption">Each candidate receives their corresponding appointment time below.</p>
        </details>
        <label v-if="sendEmail" class="invitation-confirm">
          <input v-model="reviewed" aria-label="Confirm interview details" type="checkbox" :disabled="busy" />
          I reviewed the selected recipients and interview details.
        </label>
        <p v-if="disabledReason" :id="formId + '-send-reason'" class="scr-caption" role="status">{{ disabledReason }}</p>
        <details class="interview-appointment-preview">
          <summary>{{ selectionCount }} interview{{ selectionCount === 1 ? '' : 's' }} to schedule</summary>
          <ol><li v-for="appointment in appointments" :key="appointment.id"><strong>{{ appointment.name }}</strong><span>{{ appointment.time || 'Choose a start time above' }}</span></li></ol>
        </details>
        <button :disabled="busy || !valid" :title="disabledReason" :aria-describedby="disabledReason ? formId + '-send-reason' : undefined">{{ busy ? 'Saving...' : sendEmail ? 'Schedule & send invitations' : 'Schedule interviews' }}</button>
      </form>
      <p v-else class="muted schedule-prompt">Select candidates to set the interview time.</p>
      </div>
    </section>
    <slot name="generator" />
    </div>
    <div class="interview-history-grid">
    <slot name="sessions" />
    <section class="panel interview-delivery-panel">
      <h2>Delivery history</h2>
      <details><summary>Delivery status help</summary><p class="scr-caption">Sent means accepted by the mail server. Check uncertain deliveries before resending. Email failures do not remove sessions.</p></details>
      <p v-if="!data.invitations.length" class="scr-caption">No invitations yet.</p>
      <div v-if="data.invitations.length" class="compact-table-wrap interview-history-scroll">
        <table class="compact-table">
          <thead><tr><th>Candidate</th><th>Interview time</th><th>Email delivery</th><th>Actions</th></tr></thead>
          <tbody>
            <tr v-for="invitation in data.invitations" :key="invitation.id">
              <td><strong>{{ invitation.candidate_name || invitation.recipient }}</strong><small>{{ invitation.recipient }}</small></td>
              <td>{{ new Date(invitation.scheduled_at).toLocaleString() }}<small>Job version {{ invitation.job_version }}</small></td>
              <td><span class="pill">{{ invitation.status }}</span><small>Attempts {{ invitation.attempts }}/3</small><details v-if="invitation.error_message"><summary>Issue</summary><p class="text-error">{{ invitation.error_message }}</p></details></td>
              <td><div class="actions"><RouterLink v-if="invitation.interview_id" :to="'/interviews/' + invitation.interview_id">Session</RouterLink>
                <a :href="invitation.meeting_url" target="_blank" rel="noopener noreferrer">Meeting link</a>
                <button v-if="invitation.status === 'queued'" class="secondary" :disabled="busy" @click="mail.cancelInvitation(invitation.id)">Cancel email</button>
                <button v-if="invitation.status === 'failed' && invitation.attempts < 3" class="secondary" :disabled="busy || !data.configured" @click="mail.retry(invitation.id)">Retry email</button>
              </div></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-if="data.total > 25 || offset" class="scr-pagination">
        <button class="secondary" :disabled="busy || !offset" @click="page(-1)">Previous</button>
        <span>{{ offset + 1 }}–{{ Math.min(offset + 25, data.total) }} of {{ data.total }}</span>
        <button class="secondary" :disabled="busy || offset + 25 >= data.total" @click="page(1)">Next</button>
      </div>
    </section>
    </div>
  </div>
</template>

<style scoped>
.interview-planner { display: grid; gap: 18px; }
.interview-tools-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(300px, 1fr); gap: 16px; align-items: start; }
.interview-tools-grid > * { min-width: 0; margin: 0; }
@media (max-width: 1250px) { .interview-tools-grid { grid-template-columns: 1fr; } }
.invitation-panel { margin: 0; }
.invitation-recipients { display: grid; gap: .65rem; margin: 1rem 0; }
.invitation-recipients label, .invitation-confirm { display: flex; align-items: flex-start; gap: .65rem; }
.invitation-recipients input[type="checkbox"], .invitation-confirm input { width: auto; margin-top: .25rem; }
.invitation-candidate { border-bottom: 1px solid #d8e2ef; padding: .65rem 0; }
.invitation-candidate-heading { display: flex; justify-content: space-between; align-items: center; gap: .75rem; flex-wrap: wrap; }
.invitation-email-editor { display: grid; gap: .5rem; margin-top: .75rem; }
.invitation-recipients small { display: block; color: #52647a; overflow-wrap: anywhere; }
.invitation-preview { border: 1px solid #d8e2ef; border-radius: .5rem; background: #f8fafc; padding: .9rem; overflow-wrap: anywhere; }
.preserve-lines { white-space: pre-wrap; }
.interview-schedule-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 20px; margin-top: 12px; align-items: start; }
.recipient-selection { min-width: 0; }.invitation-recipients, .interview-manual-candidates { height: 280px; max-height: 40vh; overflow: auto; margin: 8px 0; align-content: start; }
.invitation-candidate { padding: 8px 0; }.interview-plan-form { margin: 0; gap: 10px; }.interview-plan-form label { margin: 0; }.interview-plan-form input, .interview-plan-form textarea { margin-bottom: 0; }
.interview-history-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 16px; align-items: start; }.interview-history-grid > * { min-width: 0; margin: 0; }.interview-history-grid :deep(table) { font-size: 12px; }.interview-history-grid :deep(.table-scroll), .interview-history-grid :deep(.compact-table-wrap) { max-height: 65vh; overflow: auto; }.interview-delivery-panel > details { margin-bottom: 12px; font-size: 12px; }
@media (max-width: 1000px) { .interview-schedule-grid, .interview-history-grid { grid-template-columns: 1fr; } }
</style>
