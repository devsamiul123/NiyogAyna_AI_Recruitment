<script setup>
import { computed, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import OfficeDatePicker from './OfficeDatePicker.vue'
import { request } from '../../../shared/services/api.js'
import { useInvitations } from './useInvitations.js'
import { recipientRows } from './recipients.js'
import { defaultBody, renderBody, templateError, formatMailTime } from './invitationTemplate.js'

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
const step = ref('candidates'), editingBody = ref(false), previewIndex = ref(0)
const bodyTemplate = ref(defaultBody), bodyDraft = ref(defaultBody)
const interval = ref(30)
const minimumScore = ref(70)
const semanticMatch = ref('matching')
const semanticOptions = { matching: 'Matching', close: 'Close match', unmatched: 'Unmatched' }
const selected = ref([])
const time = ref('')
const defaultMeeting = (globalThis.location?.origin || 'http://localhost:8080') + '/candidate/interviews'
const meeting = ref(defaultMeeting)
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
    const value = await request('/office-calendar/calendar')
    if (!value?.settings || typeof value.settings.enabled !== 'boolean') throw new Error('Office calendar could not be loaded. Refresh this page.')
    if (!stopped) calendar.value = value
  }
  catch (exception) { calendarError.value = exception.message }
  finally { calendarLoading.value = false }
}
onMounted(loadCalendar)
const applicants = computed(() => recipientRows(props.manualCandidates, props.candidates, data.value.reserved_cv_ids, props.sessions))
const visibleCandidates = computed(() => applicants.value.filter(candidate =>
  !candidate.stale && Number.isFinite(candidate.result?.total_score) && candidate.result.total_score >= minimumScore.value &&
  (semanticMatch.value === 'all' || candidate.match?.label === semanticMatch.value)
))
function canSelect(candidate) {
  return Boolean(candidate.candidate_id || (candidate.score_id && !props.stale && !candidate.stale && !candidate.reserved && candidate.contact.email))
}
function selectVisible() {
  selected.value = visibleCandidates.value.filter(canSelect).map(candidate => candidate.id)
}
const recipients = computed(() => applicants.value.filter(candidate => selected.value.includes(candidate.id) && canSelect(candidate)))
const timeError = computed(() => {
  if (!time.value) return 'Choose an interview date and time.'
  if (calendar.value?.settings.enabled) return previewError.value
  return new Date(time.value).getTime() > Date.now() ? '' : 'Choose a future interview date and time.'
})
const disabledReason = computed(() => {
  if (recipients.value.length > 500) return 'Select up to 500 candidates per scheduling run.'
  if (calendarLoading.value) return 'Loading office calendar.'
  if (calendarError.value) return calendarError.value
  if (!calendar.value) return 'Loading office calendar.'
  if (previewLoading.value) return 'Checking office slots.'
  if (calendar.value.settings.enabled && !slots.value.length) return previewError.value || 'Choose a start time to preview available slots.'
  if (loading.value) return 'Wait for invitation settings to load.'
  if (props.catalogLoading) return 'Wait for candidates to load.'
  if (sendEmail.value && !data.value.configured) return 'Email delivery is unavailable. Configure SMTP before sending.'
  if (sendEmail.value && data.value.public_link_ready === false) return 'Ask an administrator to start the public tunnel before sending invitations.'
  if (sendEmail.value && props.stale) return 'Reload current approved scores before inviting candidates.'
  if (Object.keys(editors.value).length) return 'Save or cancel email changes before sending invitations.'
  if (!recipients.value.length) return 'Select at least one candidate.'
  if (!Number.isInteger(interval.value) || interval.value < 5 || interval.value > 240) return 'Use 5-240 minutes between interview starts.'
  if (timeError.value) return timeError.value
  if (sendEmail.value && recipients.value.some(row => !row.score_id || row.stale || row.reserved || !row.contact.email)) return 'Every selected applicant needs a current score and saved email. Go back to update your selection.'
  if (!sendEmail.value && recipients.value.some(row => !row.candidate_id)) return 'Some selected CVs need an invitation to create their candidate record.'
  if (sendEmail.value && templateError(bodyTemplate.value)) return templateError(bodyTemplate.value)
  return ''
})
const valid = computed(() => !disabledReason.value)
function validEmail(value) {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value.trim())
}
function editEmail(candidate) {
  if (busy.value) return
  editors.value[candidate.cv_id] = { email: candidate.contact.email || '', error: '', saving: false }
}
function cancelEmail(candidate) {
  delete editors.value[candidate.cv_id]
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
  try {
    const contact = await request('/cv-workspace/screening/jobs/' + jobId + '/files/' + candidate.cv_id + '/contact', {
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
  if (!canSelect(candidate) || busy.value) return
  selected.value = selected.value.includes(candidate.id)
    ? selected.value.filter((id) => id !== candidate.id)
    : [...selected.value, candidate.id]
}
async function send() {
  if (!valid.value || busy.value || (sendEmail.value && step.value !== 'preview')) return
  if (sendEmail.value) {
    const sent = await mail.send({
      score_ids: recipients.value.map(candidate => candidate.score_id),
      scheduled_at: scheduleStart(), interval_minutes: interval.value, calendar_version: calendar.value.version,
      body_template: bodyTemplate.value, contacts_reviewed: true,
    })
    if (sent && !stopped) {
      resetWizard()
      emit('scheduled')
    }
    return
  }
  saving.value = true
  error.value = notice.value = ''
  const jobId = props.jobId
  try {
    await request('/interviews/sessions/bulk', {
      method: 'POST', body: JSON.stringify({ job_id: jobId, candidate_ids: recipients.value.map(row => row.candidate_id),
        scheduled_at: scheduleStart(), interval_minutes: interval.value, calendar_version: calendar.value.version }),
    })
    if (!stopped && jobId === props.jobId) {
      resetWizard()
      notice.value = 'Interview sessions scheduled. No email was requested.'
      emit('scheduled')
    }
  } catch (exception) {
    if (!stopped && jobId === props.jobId) error.value = exception.message
  } finally {
    if (!stopped) saving.value = false
  }
}
function resetWizard() {
  selected.value = []; step.value = 'candidates'; editingBody.value = false; time.value = ''
}
function next() {
  if (selectionCount.value && selectionCount.value <= 500 && !Object.keys(editors.value).length) step.value = 'schedule'
}
function schedule() {
  if (!valid.value || busy.value) return
  if (sendEmail.value) { step.value = 'preview'; previewIndex.value = 0 }
  else send()
}
function editBody() { bodyDraft.value = bodyTemplate.value; editingBody.value = true }
function saveBody() {
  if (templateError(bodyDraft.value)) return
  bodyTemplate.value = bodyDraft.value.trim(); editingBody.value = false
}
const emailPreview = computed(() => renderBody(bodyTemplate.value, {
  candidate_name: recipients.value[previewIndex.value]?.contact.name || 'Candidate', job_title: props.jobTitle,
  interview_time: formatMailTime(calendar.value?.settings.enabled ? slots.value[previewIndex.value]?.start : time.value ? new Date(new Date(time.value).getTime() + previewIndex.value * interval.value * 60000).toISOString() : null),
  meeting_url: new URL(meeting.value).origin + '/interviews/[private session link]',
}))
const selectionCount = computed(() => recipients.value.length)
const appointments = computed(() => {
  return recipients.value.map((candidate, index) => ({
    id: candidate.id, name: candidate.name,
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
  if (!calendar.value?.settings.enabled || !time.value || !selectionCount.value || selectionCount.value > 500) return
  previewLoading.value = true
  try {
    const result = await request('/office-calendar/preview', { method: 'POST', body: JSON.stringify({ local_start: time.value, count: selectionCount.value, interval_minutes: interval.value, calendar_version: calendar.value.version }) })
    if (!stopped && version === previewVersion) slots.value = result.appointments
  } catch (exception) {
    if (!stopped && version === previewVersion) previewError.value = exception.message
  } finally {
    if (!stopped && version === previewVersion) previewLoading.value = false
  }
})
watch(busy, value => emit('busy-change', value), { immediate: true })
async function page(direction) {
  offset.value += direction * 25
  await mail.page(offset.value)
}
watch(() => props.jobId, (id) => {
  selected.value = []
  minimumScore.value = 70
  semanticMatch.value = 'matching'
  editors.value = {}
  time.value = ''; step.value = 'candidates'; bodyTemplate.value = bodyDraft.value = defaultBody; editingBody.value = false
  meeting.value = defaultMeeting
  offset.value = 0
  mail.load(id)
}, { immediate: true })
watch([minimumScore, semanticMatch], () => {
  selected.value = selected.value.filter(id => visibleCandidates.value.some(row => row.id === id && canSelect(row)))
})
watch(() => applicants.value.map(row => [row.id, row.score_id, row.candidate_id, row.contact.email, row.stale, row.reserved, row.result?.total_score, row.match?.label].join(':')).join('|'), () => {
  selected.value = selected.value.filter((id) => visibleCandidates.value.some((row) => row.id === id && canSelect(row)))
  for (const cvId of Object.keys(editors.value)) {
    if (!applicants.value.some((row) => row.cv_id === cvId)) delete editors.value[cvId]
  }
})
watch(() => props.stale, () => {
  editors.value = {}
  selected.value = []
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
        </div>
        <p v-if="loading" role="status">Loading invitations…</p>
        <p v-else-if="sendEmail && !data.configured" class="notice">Email delivery is unavailable. Configure SMTP to send invitations, or turn off email to schedule sessions only.</p>
        <p v-if="sendEmail && stale" class="notice">Reload current approved scores before inviting candidates.</p>
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <p v-if="notice" class="notice success" role="status">{{ notice }}</p>
        <p v-if="calendarError" class="notice error" role="alert">{{ calendarError }}</p>
        <ol class="planner-steps" aria-label="Scheduling progress">
          <li v-for="(stage, index) in [{ id: 'candidates', label: 'Candidates' }, { id: 'schedule', label: 'Date & time' }, { id: 'preview', label: 'Email preview' }]" :key="stage.id" :aria-current="step === stage.id ? 'step' : undefined" :class="{ complete: index < ['candidates', 'schedule', 'preview'].indexOf(step) }">
            <span class="planner-step-node" aria-hidden="true">{{ index + 1 }}</span><span>{{ stage.label }}</span>
          </li>
        </ol>
        <div class="interview-schedule-grid">
          <div v-if="step === 'candidates'" class="recipient-selection">
            <div class="interview-recipient-filters">
              <label :for="formId + '-score'">Minimum score <output :for="formId + '-score'">{{ minimumScore }}/100</output>
                <input :id="formId + '-score'" v-model.number="minimumScore" type="range" min="0" max="100" step="1" :disabled="busy" />
              </label>
              <label :for="formId + '-semantic'">Semantic match
                <select :id="formId + '-semantic'" v-model="semanticMatch" :disabled="busy"><option value="all">All semantic matches</option><option v-for="(label, value) in semanticOptions" :key="value" :value="value">{{ label }}</option></select>
              </label>
            </div>
            <div class="recipient-toolbar">
              <span>{{ selectionCount }} selected</span>
              <button type="button" class="text-button" :disabled="busy || catalogLoading" @click="selectVisible">Select all</button>
              <button type="button" class="text-button" :disabled="busy || !selected.length" @click="selected = []">Clear</button>
            </div>
            <div class="invitation-recipients">
              <div v-for="candidate in visibleCandidates" :key="candidate.id" class="invitation-candidate">
                <div class="invitation-candidate-heading">
                  <input :id="formId + '-candidate-' + candidate.id" type="checkbox" :checked="selected.includes(candidate.id)" :disabled="busy || !canSelect(candidate)" :aria-label="'Select ' + candidate.name" @change="toggle(candidate)" />
                  <div class="recipient-details">
                    <label :for="formId + '-candidate-' + candidate.id">{{ candidate.name }}</label>
                    <div class="recipient-meta">
                      <span>{{ candidate.result && !candidate.stale ? 'Score ' + candidate.result.total_score.toFixed(1) : 'Not scored' }}</span>
                      <span aria-hidden="true">|</span><span class="recipient-email">{{ candidate.contact.email || 'Email missing' }}</span>
                      <button v-if="!editors[candidate.cv_id]" type="button" class="text-button recipient-edit" :disabled="busy || !candidate.cv_id || candidate.stale" :title="!candidate.cv_id ? 'Available after CV scoring' : undefined" :aria-label="'Edit email for ' + candidate.name" @click="editEmail(candidate)">Edit email</button>
                    </div>
                  </div>
                </div>
                <form v-if="editors[candidate.cv_id]" class="invitation-email-editor" @submit.prevent="saveEmail(candidate)">
                  <label :for="formId + '-email-' + candidate.cv_id">Recipient email for {{ candidate.name }}</label>
                  <input :id="formId + '-email-' + candidate.cv_id" v-model="editors[candidate.cv_id].email" type="email" required maxlength="320" :disabled="editors[candidate.cv_id].saving" :aria-describedby="editors[candidate.cv_id].error ? formId + '-email-error-' + candidate.cv_id : undefined" />
                  <p v-if="editors[candidate.cv_id].error" :id="formId + '-email-error-' + candidate.cv_id" class="notice error" role="alert">{{ editors[candidate.cv_id].error }}</p>
                  <div class="actions">
                    <button type="submit" :disabled="busy || editors[candidate.cv_id].saving">{{ editors[candidate.cv_id].saving ? 'Saving...' : 'Save email' }}</button>
                    <button type="button" class="secondary" :disabled="editors[candidate.cv_id].saving" @click="cancelEmail(candidate)">Cancel</button>
                  </div>
                </form>
              </div>
              <p v-if="!visibleCandidates.length" class="scr-caption">No applicants in this view.</p>
            </div>
            <button v-if="selectionCount" :disabled="busy || selectionCount > 500 || Object.keys(editors).length > 0" @click="next">Next</button>
          </div>
          <form v-else-if="step === 'schedule'" class="stack interview-plan-form" @submit.prevent="schedule">
            <div class="compact-heading"><strong>{{ selectionCount }} selected</strong><button type="button" class="text-button" :disabled="busy" @click="step = 'candidates'">Back</button></div>
            <OfficeDatePicker v-if="calendar?.settings.enabled" v-model="time" :settings="calendar.settings" :disabled="busy" />
            <label v-else>{{ selectionCount > 1 ? "First interview" : "Interview" }} date and time ({{ timezone }})
              <input v-model="time" type="datetime-local" required :disabled="busy" :aria-invalid="Boolean(time && timeError)" :aria-describedby="time && timeError ? formId + '-time-error' : undefined" />
            </label>
            <p v-if="time && timeError" :id="formId + '-time-error'" class="notice error" role="status">{{ timeError }}</p>
            <label>Interview duration / minutes between starts
              <input v-model.number="interval" type="number" min="5" max="240" required :disabled="busy" />
            </label>
            <label class="compact-check"><input v-model="sendEmail" aria-label="Send invitation email" type="checkbox" :disabled="busy" /> Send invitation email</label>
            <p v-if="selectionCount && disabledReason" :id="formId + '-send-reason'" class="scr-caption" role="status">{{ disabledReason }}</p>
            <details class="interview-appointment-preview">
              <summary>{{ selectionCount }} interview{{ selectionCount === 1 ? '' : 's' }} to schedule</summary>
              <ol><li v-for="appointment in appointments" :key="appointment.id"><strong>{{ appointment.name }}</strong><span>{{ appointment.time || 'Choose a start time above' }}</span></li></ol>
            </details>
            <button :disabled="busy || !valid" :title="disabledReason" :aria-describedby="selectionCount && disabledReason ? formId + '-send-reason' : undefined">{{ busy ? 'Saving...' : 'Schedule' }}</button>
          </form>
          <section v-else class="invitation-review">
            <p class="scr-caption">Each recipient gets a private link to their interview. The final link is created when the email is sent.</p>
            <div class="compact-heading"><h3>Email preview</h3><button class="text-button" :disabled="busy" @click="step = 'schedule'">Back</button><button v-if="!editingBody" class="secondary" :disabled="busy" @click="editBody">Edit email</button></div>
            <label>Preview recipient<select v-model.number="previewIndex" :disabled="busy"><option v-for="(candidate, index) in recipients" :key="candidate.id" :value="index">{{ candidate.name }} / {{ candidate.contact.email }}</option></select></label>
            <template v-if="editingBody">
              <p class="scr-caption" v-pre>Keep {{candidate_name}} and {{meeting_url}}. You can move them anywhere in the body.</p>
              <label>Email body<textarea v-model="bodyDraft" maxlength="6000" rows="10" :disabled="busy"></textarea></label>
              <p v-if="templateError(bodyDraft)" class="notice error">{{ templateError(bodyDraft) }}</p>
              <div class="actions"><button :disabled="busy || Boolean(templateError(bodyDraft))" @click="saveBody">Save email</button><button class="secondary" :disabled="busy" @click="editingBody = false">Cancel edit</button></div>
            </template>
            <template v-else><p class="mail-subject">Subject: Interview invitation: {{ jobTitle }}</p><pre class="mail-body">{{ emailPreview }}</pre></template>
            <p v-if="disabledReason" class="notice error" role="alert">{{ disabledReason }}</p>
            <button :disabled="busy || !valid || editingBody" @click="send">{{ busy ? 'Sending...' : 'Send invitation' }}</button>
          </section>
        </div>
      </section>
      <div class="interview-tools-side">
        <slot name="generator" />
        <section class="panel interview-delivery-panel">
          <h2>History</h2>
          <p v-if="!data.invitations.length" class="scr-caption">No invitations yet.</p>
          <div v-if="data.invitations.length" class="compact-table-wrap interview-history-scroll">
            <table class="compact-table">
              <thead><tr><th>Candidate</th><th>Interview time</th><th>Email delivery</th></tr></thead>
              <tbody>
                <tr v-for="invitation in data.invitations" :key="invitation.id">
                  <td><strong>{{ invitation.candidate_name || invitation.recipient }}</strong><small>{{ invitation.recipient }}</small></td>
                  <td>{{ new Date(invitation.scheduled_at).toLocaleString() }}</td>
                  <td><span class="pill">{{ invitation.status }}</span><small class="delivery-attempts">Attempts {{ invitation.attempts }}/3</small><details v-if="invitation.error_message"><summary>Issue</summary><p class="text-error">{{ invitation.error_message }}</p></details>
                    <button v-if="invitation.status === 'failed' && invitation.attempts < 3" class="text-button" :disabled="busy || !data.configured" title="Retry failed email delivery" @click="mail.retry(invitation.id)">Resend</button>
                  </td>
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
    <div class="interview-sessions-full"><slot name="sessions" /></div>
  </div>
</template>

<style scoped>
.interview-planner { display: grid; gap: 18px; }
.interview-tools-grid { display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(300px, 1fr); gap: 16px; align-items: start; }
.interview-tools-grid > * { min-width: 0; margin: 0; }
@media (max-width: 1250px) { .interview-tools-grid { grid-template-columns: 1fr; } }
.invitation-panel { margin: 0; }
.invitation-recipients input[type="checkbox"] { width: 16px; height: 16px; min-height: 0; flex: 0 0 16px; margin: 0; padding: 0; }
.invitation-candidate-heading { display: flex; align-items: center; gap: 9px; }
.invitation-email-editor { display: grid; gap: .5rem; margin-top: .75rem; }
.interview-schedule-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 20px; margin-top: 12px; align-items: start; }
.recipient-selection, .interview-plan-form { min-width: 0; }
.interview-recipient-filters { display: grid; grid-template-columns: minmax(0, 1fr) minmax(150px, .7fr); gap: 16px; align-items: end; }
.interview-recipient-filters label { display: block; margin: 0; min-width: 0; }
.interview-recipient-filters output { float: right; font-variant-numeric: tabular-nums; }
.interview-recipient-filters input, .interview-recipient-filters select { display: block; margin-top: 5px; }
.interview-recipient-filters input[type="range"] { padding: 0; min-height: 32px; accent-color: #2456a6; }
@media (max-width: 550px) { .interview-recipient-filters { grid-template-columns: 1fr; gap: 10px; } }
.recipient-toolbar { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; margin-top: 6px; font-size: 11px; }
.recipient-toolbar > span { margin-right: auto; }
.recipient-toolbar button { padding: 4px; font-size: 11px; }
.invitation-recipients { display: grid; height: 280px; max-height: 40vh; overflow: auto; margin: 8px 0; align-content: start; scrollbar-gutter: stable; }
.invitation-candidate { border-bottom: 1px solid #d8e2ef; padding: 9px 0; }
.recipient-details { display: grid; gap: 1px; flex: 1; min-width: 0; }
.recipient-details label { display: block; margin: 0; font-size: 12px; line-height: 1.35; overflow-wrap: anywhere; }
.recipient-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; margin: 0; line-height: 1.35; font-size: 11px; color: #64748b; }
.recipient-email { overflow-wrap: anywhere; }
.recipient-meta .recipient-edit { padding: 2px 6px; min-height: 0; font-size: 11px; line-height: 1.35; background: transparent; }
.recipient-meta .recipient-edit:hover:not(:disabled), .recipient-meta .recipient-edit:focus-visible { background: transparent; color: #123c82; text-decoration: underline; text-underline-offset: 3px; }
.interview-plan-form { margin: 0; gap: 10px; grid-template-columns: minmax(0, 1fr); }
.interview-plan-form label { margin: 0; }
.interview-plan-form input, .interview-plan-form textarea { margin-bottom: 0; }
.interview-plan-form > button { width: fit-content; }
.interview-tools-side { display: grid; gap: 16px; min-width: 0; }
.interview-tools-side > *, .interview-tools-side :deep(.synthetic-transcripts), .interview-sessions-full > * { margin: 0; min-width: 0; }
.interview-history-scroll { max-height: 65vh; overflow: auto; }
.interview-delivery-panel > details { margin-bottom: 12px; font-size: 12px; }
.interview-delivery-panel th, .interview-delivery-panel td { padding: 7px 8px; }
.interview-delivery-panel .delivery-attempts { white-space: nowrap; }
.interview-delivery-panel td > small { display: block; color: #64748b; }
.interview-delivery-panel td > button { margin-top: 4px; font-size: 11px; min-height: 28px; }
.interview-sessions-full { min-width: 0; }
@media (max-width: 1000px) { .interview-schedule-grid { grid-template-columns: 1fr; } }
.planner-steps { display: flex; padding: 6px 0; margin: 0; list-style: none; color: #64748b; font-size: 11px; }
.planner-steps li { position: relative; display: flex; flex: 1; flex-direction: column; align-items: center; gap: 6px; text-align: center; }
.planner-steps li:not(:last-child)::after { content: ''; position: absolute; top: 14px; left: calc(50% + 18px); right: calc(-50% + 18px); height: 2px; background: #dce2eb; }
.planner-step-node { display: grid; place-items: center; width: 30px; height: 30px; border: 1px solid #dce2eb; border-radius: 50%; background: #f8fafc; }
.planner-steps [aria-current="step"] { color: #2456a6; font-weight: 600; }
.planner-steps [aria-current="step"] .planner-step-node { border-color: #2456a6; box-shadow: 0 0 0 3px #eaf0fa; background: #eaf0fa; }
.planner-steps .complete .planner-step-node { color: white; background: #2456a6; border-color: #2456a6; }
.planner-steps li.complete::after { background: #2456a6; }
.invitation-review { display: grid; gap: 12px; min-width: 0; }
.invitation-review select, .invitation-review textarea { display: block; margin-top: 5px; }
.mail-body { margin: 0; padding: 14px; white-space: pre-wrap; overflow-wrap: anywhere; background: #f8fafc; border: 1px solid #dce2eb; border-radius: 8px; font: inherit; font-size: 13px; }
.mail-subject { margin: 0; font-weight: 600; }
</style>
