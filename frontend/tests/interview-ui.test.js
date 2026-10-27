import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, ref, shallowRef } from 'vue'

globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null })
async function compile(path) {
  const url = new URL('../src/features/interviews/' + path, import.meta.url)
  const { descriptor } = parse(await readFile(url, 'utf8'))
  let code = compileScript(descriptor, { id: path, inlineTemplate: true }).content
  for (const match of [...code.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    let target
    if (name === 'vue-router') target = 'data:text/javascript,' + encodeURIComponent('export const useRoute = () => ({ params: { sessionId: "room" } })')
    else if (/\buse(?:Auth|Interview\w+)\b/.test(name)) {
      const functionName = /use\w+/.exec(name)[0]
      target = 'data:text/javascript,' + encodeURIComponent(`export const ${functionName} = () => globalThis.interviewTestMocks.${functionName}`)
    } else if (name.endsWith('.vue')) {
      const component = await compile(new URL(name, url).pathname.split('/features/interviews/')[1])
      globalThis.InterviewTestComponents ||= {}
      globalThis.InterviewTestComponents[name] = component
      target = 'data:text/javascript,' + encodeURIComponent('export default globalThis.InterviewTestComponents[' + JSON.stringify(name) + ']')
    } else target = name.startsWith('.') ? new URL(name, url).href : import.meta.resolve(name)
    code = code.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return (await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))).default
}
const Sessions = await compile('schedule/InterviewSessionsPage.vue')
const Room = await compile('room/InterviewRoomPage.vue')
const Identity = await compile('room/IdentityPanel.vue')
const SessionList = await compile('schedule/InterviewSessionList.vue')
const OfficePicker = await compile('schedule/OfficeDatePicker.vue')
function element(type, text = '') {
  const el = { type, text, props: {}, style: {}, children: [], parent: null, value: '', listeners: {}, tagName: type.toUpperCase(),
    getRootNode: () => globalThis.document, play: async () => {},
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn) }, removeEventListener() {} }
  Object.defineProperty(el, 'options', { get: () => descendants(el).filter((child) => child.type === 'option') })
  Object.defineProperty(el, 'selectedIndex', { set: (index) => el.options.forEach((option, i) => { option.selected = i === index }) })
  return el
}
const descendants = (root) => root.children.flatMap((child) => [child, ...descendants(child)])
const content = (root) => root.type === '#comment' ? '' : root.text + root.children.map(content).join('')
function mount(Component, props = {}) {
  const renderer = createRenderer({
    createElement: element, createText: (text) => element('#text', text), createComment: (text) => element('#comment', text),
    setText: (el, text) => { el.text = text }, setElementText: (el, text) => { el.text = text; el.children = [] },
    patchProp(el, key, old, value) { el.props[key] = value; if (key === 'value') { el.value = value; el._value = value } },
    insert(el, parent, anchor) { if (el.parent) el.parent.children.splice(el.parent.children.indexOf(el), 1); el.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; parent.children.splice(index < 0 ? parent.children.length : index, 0, el) },
    remove: (el) => el.parent?.children.splice(el.parent.children.indexOf(el), 1), parentNode: (el) => el.parent,
    nextSibling: (el) => el.parent?.children[el.parent.children.indexOf(el) + 1] || null,
  })
  const root = element('root')
  const app = renderer.createApp({ render: () => h(Component, props) })
  app.component('RouterLink', { props: ['to'], setup: (props, { slots }) => () => h('a', { href: props.to }, slots.default?.()) })
  app.mount(root)
  return { root, stop: () => app.unmount(), find: (fn) => descendants(root).find(fn) }
}
async function flush() { await nextTick(); await new Promise((resolve) => setImmediate(resolve)); await nextTick() }
async function change(el, value) {
  el.value = value
  for (const option of el.options) option.selected = option._value === value
  for (const fn of el.listeners.change || []) await fn({ target: el })
  await flush()
}

test('one scheduling form creates a session without email or a manual CV choice', async () => {
  globalThis.interviewTestMocks = { useAuth: { user: ref({ role: 'interviewer' }) } }
  const original = globalThis.fetch
  const calls = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/interviews/synthetic/')) return new Response('[]')
    if (url.includes('/office-calendar/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    calls.push({ url, options })
    const value = url.includes('/interviews/invitations/') ? { configured: false, invitations: [], total: 0, reserved_cv_ids: [] }
      : url.includes('/ranking') ? { candidates: [{ id: 'score', candidate_id: 'candidate', cv_id: 'cv', contact: { name: 'Alex' }, result: { total_score: 80 }, match: { label: 'matching' } }], cohort: null }
      : url.includes('/candidates') ? [{ id: 'candidate', job_id: 'job', full_name: 'Alex', user_id: 'account' }]
      : url.includes('/jobs') ? [{ id: 'job', title: 'Engineer' }] : []
    return new Response(JSON.stringify(value), { status: 200 })
  }
  const ui = mount(Sessions)
  try {
    await flush()
    await change(ui.find(el => el.props.id === 'session-job'), 'job')
    await flush()
    assert(ui.find(el => el.props.id === 'synthetic-interviews'))
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Select all').props.onClick()
    await flush()
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Next').props.onClick()
    await flush()
    ui.find(el => el.props['aria-label'] === 'Send invitation email').props['onUpdate:modelValue'](false)
    await flush()
    assert.equal(ui.find(el => el.props.id === 'session-cv'), undefined)
    const date = ui.find(el => el.props.type === 'datetime-local')
    date.value = '2030-01-01T10:00'
    for (const fn of date.listeners.input || []) await fn({ target: date })
    await flush()
    await ui.find(el => el.type === 'form').props.onSubmit({ preventDefault() {} })
    const sent = calls.find(call => call.options.method === 'POST')
    const payload = JSON.parse(sent.options.body)
    assert.equal(sent.url, '/api/v1/interviews/sessions/bulk')
    assert.deepEqual(payload.candidate_ids, ['candidate'])
    assert.equal('cv_id' in payload, false)
    assert.equal(calls.some(call => call.options.method === 'POST' && call.url.includes('/interviews/invitations/')), false)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('room renders a remote stage, inset self preview, Bangla subtitles and the linked CV without a face match', async () => {
  const session = ref({ id: 'room', candidate_name: 'Alex', job_title: 'Engineer', role: 'interviewer', status: 'in_progress', started_at: new Date(Date.now() - 2000).toISOString(), transcription_consent: {} })
  const stream = { getTracks: () => [], getVideoTracks: () => [] }
  globalThis.interviewTestMocks = {
    useInterviewSession: { session, error: ref(''), busy: ref(false), loading: ref(false), load() {}, stop() {} },
    useInterviewCall: { localStream: shallowRef(stream), remoteStream: shallowRef(stream), state: ref('connected'), error: ref(''), muted: ref(false), cameraOff: ref(false), connected: ref(true), disconnect() {} },
    useInterviewTranscript: { turns: ref([{ id: 'turn', text: '\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf', speaker: 'mixed', start_ms: 0, end_ms: 1500 }]), pending: ref(0), unsent: ref(0), errors: ref([]), error: ref(''), capturing: ref(true), loaded: ref(false), load() {}, stopCapture() {}, updateSession() {}, stop() {} },
    useInterviewIdentity: { identity: ref({ state: 'unknown', reason: 'not_checked', profile: { name: 'Alex', email: 'alex@example.com', cv_filename: 'linked.pdf', summary: { skills: 'Python and SQL' }, areas_to_probe: [], pre_interview_score: 81 } }), busy: ref(false), error: ref(''), load() {}, stop() {} }
  }
  const ui = mount(Room)
  try {
    await flush()
    const preview = ui.find((el) => el.props.class === 'self-preview')
    assert(preview.children.some((el) => el.type === 'video'))
    const subtitle = ui.find((el) => el.props.class === 'video-subtitle')
    assert(content(subtitle).includes('\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf'))
    assert.equal(subtitle.parent.props.class, 'video-stage')
    assert(content(ui.root).includes('Python and SQL'))
    assert(content(ui.root).includes('81'))
    assert.equal(descendants(ui.root).filter((el) => el.type === 'video').length, 2)
    const consent = () => descendants(ui.find(el => el.type === 'label' && content(el).includes('AssemblyAI'))).find(el => el.props.type === 'checkbox')
    session.value = { ...session.value, transcription_configured: false }
    await flush()
    assert.equal(consent().props.disabled, true)
    assert(content(ui.root).includes('configure AssemblyAI'))
    session.value = { ...session.value, transcription_consent: { interviewer: { enabled: true } } }
    await flush()
    assert.equal(consent().props.disabled, false)
    session.value = { ...session.value, transcription_configured: true }
    await flush()
    assert.equal(consent().props.disabled, false)
    session.value = { ...session.value, role: 'candidate' }
    await flush()
    assert.equal(ui.find(el => el.props.class === 'video-subtitle'), undefined)
    assert.equal(ui.find(el => el.type === 'button' && content(el).trim().startsWith('Transcript')), undefined)
    assert(!content(ui.root).includes('\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf'))
  } finally { ui.stop() }
})

test('a candidate can withdraw the stored face reference after the interview ends', async () => {
  let withdrawn = 0
  globalThis.interviewTestMocks = { useInterviewIdentity: {
    identity: ref({ state: 'unknown', enrolled: true, reference_expires_at: '2030-01-01T00:00:00Z' }), busy: ref(false), error: ref(''),
    load() {}, stop() {}, withdraw: async () => { withdrawn++ }
  } }
  const ui = mount(Identity, { session: { id: 'room', role: 'candidate', status: 'completed' } })
  try {
    const button = ui.find((el) => el.type === 'button' && content(el) === 'Withdraw & delete')
    assert(button && !button.props.disabled)
    await button.props.onClick()
    assert.equal(withdrawn, 1)
    assert.equal(ui.find((el) => el.type === 'button' && content(el) === 'Check now'), undefined)
  } finally { ui.stop() }
})


test('bulk scheduling shares the selected job, candidate list and staggered start input', async () => {
  globalThis.interviewTestMocks = { useAuth: { user: ref({ role: 'interviewer' }) } }
  const original = globalThis.fetch, actions = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/interviews/synthetic/')) return new Response('[]')
    if (url.includes('/office-calendar/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') { actions.push({ url, body: JSON.parse(options.body) }); return new Response('[]') }
    const value = url.includes('/interviews/invitations/') ? { configured: false, invitations: [], total: 0, reserved_cv_ids: [] }
      : url.includes('/ranking') ? { candidates: ['one', 'two'].map(id => ({ id: 'score-' + id, candidate_id: id, cv_id: 'cv-' + id, result: { total_score: 80 }, match: { label: 'matching' } })) }
      : url.includes('/candidates') ? [{ id: 'one', job_id: 'job', full_name: 'Alex' }, { id: 'two', job_id: 'job', full_name: 'Robin' }]
      : url.includes('/jobs') ? [{ id: 'job', title: 'Engineer' }] : []
    return new Response(JSON.stringify(value))
  }
  const ui = mount(Sessions)
  try {
    await flush()
    await change(ui.find(el => el.props.id === 'session-job'), 'job')
    await flush()
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Select all').props.onClick()
    await flush()
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Next').props.onClick()
    await flush()
    ui.find(el => el.props['aria-label'] === 'Send invitation email').props['onUpdate:modelValue'](false)
    await flush()
    const date = ui.find(el => el.props.type === 'datetime-local')
    date.value = '2030-01-01T10:00'
    for (const fn of date.listeners.input || []) await fn({ target: date })
    await flush()
    const interval = ui.find(el => el.props.type === 'number' && el.props.max === '240')
    interval.props['onUpdate:modelValue'](45)
    await flush()
    assert(content(ui.root).includes('2 interviews to schedule'))
    await ui.find(el => el.type === 'form').props.onSubmit({ preventDefault() {} })
    assert.equal(actions[0].url, '/api/v1/interviews/sessions/bulk')
    assert.deepEqual(actions[0].body.candidate_ids, ['one', 'two'])
    assert.equal(actions[0].body.interval_minutes, 45)
  } finally { ui.stop(); globalThis.fetch = original }
})


test('schedule and email share one job/time form and refresh saved rooms plus linked delivery history', async () => {
  globalThis.interviewTestMocks = { useAuth: { user: ref({ role: 'interviewer' }) } }
  const original = globalThis.fetch, actions = []
  let saved = false
  const candidate = { id: 'score', cv_id: 'cv', filename: 'alex.pdf', contact: { name: 'Alex', email: 'alex@example.com' }, result: { total_score: 80 }, match: { label: 'matching' } }
  const session = { id: 'room', job_id: 'job', candidate_id: 'candidate', candidate_name: 'Alex', job_title: 'Engineer', scheduled_at: '2030-01-01T10:00:00Z', status: 'scheduled', candidate_account_linked: true }
  globalThis.fetch = async (url, options) => {
    if (url.includes('/interviews/synthetic/')) return new Response('[]')
    if (url.includes('/office-calendar/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') { actions.push({ url, body: JSON.parse(options.body) }); saved = true; return new Response('[]') }
    const value = url.includes('/interviews/invitations/') ? { configured: true, invitations: saved ? [{ id: 'invitation', interview_id: 'room', candidate_name: 'Alex', recipient: 'alex@example.com', scheduled_at: session.scheduled_at, meeting_url: 'http://localhost:8080/candidate/interviews', status: 'queued', attempts: 0, job_version: 1 }] : [], total: saved ? 1 : 0, reserved_cv_ids: saved ? ['cv'] : [] }
      : url.includes('/ranking') ? { candidates: [candidate], cohort: null }
      : url.includes('/candidates') ? []
      : url.includes('/jobs') ? [{ id: 'job', title: 'Engineer', current_version: 1, approved_version: 1 }]
      : saved ? [session] : []
    return new Response(JSON.stringify(value))
  }
  const ui = mount(Sessions)
  try {
    await flush()
    await change(ui.find(el => el.props.id === 'session-job'), 'job')
    await flush()
    await ui.find(el => el.type === 'input' && el.props.type === 'checkbox' && el.props.onChange).props.onChange()
    await flush()
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Next').props.onClick()
    await flush()
    const date = ui.find(el => el.props.type === 'datetime-local')
    date.value = '2030-01-01T10:00'
    for (const fn of date.listeners.input || []) await fn({ target: date })
    await flush()
    assert.equal(descendants(ui.root).filter(el => el.props.id === 'session-job').length, 1)
    assert.equal(descendants(ui.root).filter(el => el.props.type === 'datetime-local').length, 1)
    await ui.find(el => el.type === 'form' && el.props.class === 'stack interview-plan-form').props.onSubmit({ preventDefault() {} })
    await flush(); await flush()
    assert.equal(actions.length, 0)
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Send invitation').props.onClick()
    await flush(); await flush()
    assert.equal(actions.length, 1)
    assert.equal(actions[0].url, '/api/v1/interviews/invitations/jobs/job')
    assert.deepEqual(actions[0].body.score_ids, ['score'])
    assert.equal(actions[0].body.interval_minutes, 30)
    assert(content(ui.root).includes('Sessions saved and invitations queued'))
    assert(content(ui.root).includes('Your sessions') && content(ui.root).includes('History'))
    assert(ui.find(el => el.type === 'a' && content(el) === 'Join room' && el.props.href === '/interviews/room'))
    assert.equal(ui.find(el => el.type === 'a' && content(el) === 'Session'), undefined)
    assert.equal(ui.find(el => el.type === 'a' && content(el) === 'Meeting link'), undefined)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('candidate interview view never loads private ranking or delivery history', async () => {
  globalThis.interviewTestMocks = { useAuth: { user: ref({ role: 'candidate' }) } }
  const original = globalThis.fetch, calls = []
  globalThis.fetch = async url => { calls.push(url); return new Response('[]') }
  const ui = mount(Sessions)
  try {
    await flush()
    assert(calls.every(url => url.includes('/interviews/sessions?')))
    assert(!content(ui.root).includes('History') && !content(ui.root).includes('Schedule & invite'))
  } finally { ui.stop(); globalThis.fetch = original }
})


test('session list follows its job, searches candidate names, and confirms deletion before requesting it', async () => {
  const original = globalThis.fetch, calls = []
  let deleted = 0
  const sessions = [
    { id: 'one', job_id: 'job', candidate_name: 'Alex', job_title: 'Engineer', status: 'scheduled', scheduled_at: '2030-01-01T10:00:00Z' },
    { id: 'two', job_id: 'job', candidate_name: 'Robin', job_title: 'Engineer', status: 'completed', scheduled_at: '2030-01-01T10:30:00Z' },
    { id: 'other', job_id: 'other-job', candidate_name: 'Alex', job_title: 'Designer', status: 'scheduled', scheduled_at: '2030-01-02T10:00:00Z' },
  ]
  globalThis.fetch = async (url, options) => {
    if (url.includes('/interviews/synthetic/')) return new Response('[]')
    if (url.includes('/office-calendar/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 }); calls.push({ url, method: options.method }); return new Response(null, { status: 204 }) }
  const ui = mount(SessionList, { sessions, jobId: 'job', role: 'interviewer', onDeleted: () => { deleted++ } })
  let guest
  try {
    assert.equal(ui.find(el => el.props.id === 'sessions-candidate-filter'), undefined)
    assert(!content(ui.root).includes('Designer'))
    ui.find(el => el.props.id === 'sessions-candidate-search').props['onUpdate:modelValue'](' alex ')
    await flush()
    assert(!content(ui.root).includes('Robin'))
    await ui.find(el => el.props['aria-label'] === 'Delete interview session for Alex').props.onClick()
    await flush()
    assert.equal(calls.length, 0)
    assert(ui.find(el => el.props.role === 'alertdialog'))
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Cancel').props.onClick()
    await flush()
    assert.equal(calls.length, 0)
    await ui.find(el => el.props['aria-label'] === 'Delete interview session for Alex').props.onClick()
    await flush()
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Delete session and data').props.onClick()
    assert.deepEqual(calls, [{ url: '/api/v1/interviews/sessions/one', method: 'DELETE' }])
    assert.equal(deleted, 1)
    guest = mount(SessionList, { sessions, jobId: 'job', role: 'candidate' })
    assert.equal(guest.find(el => el.props['aria-label']?.startsWith('Delete interview session')), undefined)
  } finally { guest?.stop(); ui.stop(); globalThis.fetch = original }
})

test('sessions default to scheduled, sort newest creation first and switch to completed without a creation column', async () => {
  const ui = mount(SessionList, { jobId: 'job', role: 'interviewer', sessions: [
    { id: 'older', job_id: 'job', candidate_name: 'Older record', job_title: 'Role', status: 'scheduled', scheduled_at: '2031-01-01T10:00:00Z', created_at: '2026-10-01T10:00:00Z' },
    { id: 'newer', job_id: 'job', candidate_name: 'Newer record', job_title: 'Role', status: 'scheduled', scheduled_at: '2030-01-01T10:00:00Z', created_at: '2026-10-02T10:00:00Z' },
    { id: 'done', job_id: 'job', candidate_name: 'Finished record', job_title: 'Role', status: 'completed', scheduled_at: '2030-01-02T10:00:00Z', created_at: '2026-10-03T10:00:00Z' },
  ] })
  try {
    await flush()
    const status = ui.find(el => el.props.id === 'sessions-status')
    assert.equal(status.options.find(option => option.selected)._value, 'scheduled')
    assert(content(ui.root).indexOf('Newer record') < content(ui.root).indexOf('Older record'))
    assert(!content(ui.root).includes('Finished record'))
    assert(!descendants(ui.root).some(el => el.type === 'th' && content(el).includes('Created')))
    status.props['onUpdate:modelValue']('completed')
    await flush()
    assert(content(ui.root).includes('Finished record'))
    assert(!content(ui.root).includes('Older record') && !content(ui.root).includes('Newer record'))
  } finally { ui.stop() }
})

test('session batch selection confirms before sending one job-scoped deletion and excludes hidden statuses', async () => {
  const original = globalThis.fetch, calls = []
  globalThis.fetch = async (url, options) => { calls.push({ url, options }); return new Response(null, { status: 204 }) }
  const sessions = ['one', 'two', 'done'].map(id => ({ id, job_id: 'job', candidate_name: id, job_title: 'Role', status: id === 'done' ? 'completed' : 'scheduled', scheduled_at: '2030-01-01T10:00:00Z' }))
  let deleted = 0
  const ui = mount(SessionList, { sessions, jobId: 'job', role: 'interviewer', onDeleted: () => deleted++ })
  try {
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Select all in this view').props.onClick()
    await flush()
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Delete selected (2)').props.onClick()
    await flush()
    assert.equal(calls.length, 0)
    assert(ui.find(el => el.props.role === 'alertdialog'))
    await ui.find(el => el.type === 'button' && content(el).trim() === 'Delete selected sessions and data').props.onClick()
    await flush()
    assert.equal(calls.length, 1)
    assert.equal(calls[0].url, '/api/v1/interviews/sessions/bulk')
    assert.equal(calls[0].options.method, 'DELETE')
    assert.deepEqual(JSON.parse(calls[0].options.body), { job_id: 'job', session_ids: ['one', 'two'] })
    assert.equal(deleted, 1)
    assert.equal(ui.find(el => el.props.role === 'alertdialog'), undefined)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('office date picker displays holidays and uses specific-date hours on a weekly holiday', async () => {
  const settings = { range_start: '2030-01-01', range_end: '2030-01-07', timezone: 'Asia/Dhaka',
    week: Array.from({ length: 7 }, (_, weekday) => ({ weekday, closed: weekday === 6, start: '09:00', end: '17:00', breaks: [] })),
    common: { breaks: [{ label: 'Lunch', start: '12:00', end: '13:00' }] },
    holidays: [{ date: '2030-01-02', label: 'Public holiday' }],
    date_overrides: [{ date: '2030-01-06', closed: false, start: '10:00', end: '14:00', breaks: null }],
  }
  const ui = mount(OfficePicker, { settings, modelValue: '2030-01-06T10:00' })
  try {
    await flush()
    assert(ui.find(el => el.props['aria-label'] === '2030-01-02: Public holiday').props.disabled)
    assert(!ui.find(el => el.props['aria-label']?.startsWith('2030-01-06:')).props.disabled)
    assert(content(ui.root).includes('10:00') && content(ui.root).includes('14:00') && content(ui.root).includes('Lunch'))
  } finally { ui.stop() }
})

test('calendar keeps a time chosen before the date without emitting an incomplete datetime', async () => {
  const updates = []
  const settings = { range_start: '2030-01-01', range_end: '2030-01-07', timezone: 'Asia/Dhaka', holidays: [],
    week: Array.from({ length: 7 }, (_, weekday) => ({ weekday, closed: false, start: '09:00', end: '17:00', breaks: [] })) }
  const ui = mount(OfficePicker, { settings, modelValue: '', 'onUpdate:modelValue': value => updates.push(value) })
  try {
    const clock = ui.find(el => el.props.type === 'time')
    await clock.props.onInput({ target: { value: '11:30' } })
    await flush()
    assert.deepEqual(updates, [])
    await ui.find(el => el.props['aria-label']?.startsWith('2030-01-01:')).props.onClick()
    assert.deepEqual(updates, ['2030-01-01T11:30'])
  } finally { ui.stop() }
})
