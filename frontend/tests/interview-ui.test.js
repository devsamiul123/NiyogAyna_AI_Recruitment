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
    else if (name.includes('/composables/')) {
      const functionName = /use\w+/.exec(name)[0]
      target = 'data:text/javascript,' + encodeURIComponent(`export const ${functionName} = () => globalThis.interviewTestMocks.${functionName}`)
    } else if (name.endsWith('.vue')) {
      const component = await compile(name.slice(2))
      globalThis.InterviewTestIdentityPanel = component
      target = 'data:text/javascript,export default globalThis.InterviewTestIdentityPanel'
    } else target = name.startsWith('.') ? new URL(name, url).href : import.meta.resolve(name)
    code = code.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return (await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))).default
}
const Sessions = await compile('InterviewSessionsPage.vue')
const Room = await compile('InterviewRoomPage.vue')
const Identity = await compile('IdentityPanel.vue')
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

test('scheduling automatically looks up the candidate CV and submits without a manual CV choice', async () => {
  globalThis.interviewTestMocks = { useAuth: { user: ref({ role: 'interviewer' }) } }
  const original = globalThis.fetch
  const calls = []
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options })
    const value = url.includes('/candidate-cv/') ? { cv_id: 'cv', filename: 'linked.pdf' }
      : url.includes('/candidates') ? [{ id: 'candidate', job_id: 'job', full_name: 'Alex', user_id: 'account' }]
      : url.includes('/jobs') ? [{ id: 'job', title: 'Engineer' }] : []
    return new Response(JSON.stringify(value), { status: 200 })
  }
  const ui = mount(Sessions)
  try {
    await flush()
    await change(ui.find((el) => el.props.id === 'session-job'), 'job')
    await change(ui.find((el) => el.props.id === 'session-candidate'), 'candidate')
    assert.equal(ui.find((el) => el.props.id === 'session-cv'), undefined)
    assert(content(ui.root).includes('CV linked automatically: linked.pdf'))
    const date = ui.find((el) => el.props.type === 'datetime-local')
    date.value = '2030-01-01T10:00'
    for (const fn of date.listeners.input || []) await fn({ target: date })
    await ui.find((el) => el.type === 'form').props.onSubmit({ preventDefault() {} })
    const sent = calls.find((call) => call.options.method === 'POST')
    const payload = JSON.parse(sent.options.body)
    assert.equal(payload.candidate_id, 'candidate')
    assert.equal('cv_id' in payload, false)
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
