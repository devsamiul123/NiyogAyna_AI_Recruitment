import assert from 'node:assert/strict'
import { useAISelection } from '../src/composables/useAISelection.js'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive } from 'vue'

globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null })
async function compileComponent(path) {
  const url = new URL('../src/features/' + path, import.meta.url)
  const { descriptor } = parse(await readFile(url, 'utf8'))
  let code = compileScript(descriptor, { id: path, inlineTemplate: true }).content
  code = code.replace(/^import ['"][^'"]+\.css['"];?$/gm, '')
  for (const match of [...code.matchAll(/from ['"]([^'"\r\n]+)['"](?=;?$)/gm)]) {
    const target = match[1] === './mermaid.js'
      ? 'data:text/javascript;base64,' + Buffer.from('export const renderMermaid = (...args) => globalThis.renderTestMermaid(...args)').toString('base64')
      : match[1].endsWith('.vue') ? 'data:text/javascript,' + encodeURIComponent('export default { render() { return null } }')
      : match[1].startsWith('.') ? new URL(match[1], url).href : import.meta.resolve(match[1])
    code = code.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return (await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))).default
}
const InvitationPanel = await compileComponent('interviews/InterviewPlanner.vue')
const DiagramsPage = await compileComponent('admin/DiagramsPage.vue')
const SyntheticCVPage = await compileComponent('cvs/SyntheticCVPage.vue')
const CandidatesPage = await compileComponent('candidates/CandidatesPage.vue')
const SyntheticTranscripts = await compileComponent('interviews/SyntheticTranscripts.vue')
const OfficeCalendar = await compileComponent('admin/OfficeCalendarPage.vue')
const AISelector = await compileComponent('../components/AISelector.vue')
const ProcessingLimits = await compileComponent('admin/ProcessingLimitsPage.vue')
const InterviewWorkflow = await compileComponent('post_interview/InterviewAnalysisWorkflow.vue')
const InterviewSummary = await compileComponent('post_interview/InterviewAnalysisSummary.vue')
const CVOverview = await compileComponent('cvs/CVOverview.vue')
const ProcessingQueue = await compileComponent('cvs/ProcessingQueue.vue')
const WorkflowProgress = await compileComponent('../components/WorkflowProgress.vue')
function node(type, text = '') {
  const element = { type, text, props: {}, children: [], parent: null, value: '', listeners: {},
    tagName: type.toUpperCase(), getRootNode: () => globalThis.document,
    addEventListener(name, fn) { (this.listeners[name] ||= []).push(fn) }, removeEventListener() {} }
  Object.defineProperty(element, 'options', { get: () => descendants(element).filter((child) => child.type === 'option') })
  Object.defineProperty(element, 'selectedIndex', { set: (index) => element.options.forEach((option, i) => { option.selected = i === index }) })
  return element
}
function descendants(root) { return root.children.flatMap((child) => [child, ...descendants(child)]) }
function content(root) { return root.type === '#comment' ? '' : root.text + root.children.map(content).join('') }
function mount(Component, values = {}) {
  const renderer = createRenderer({
    createElement: (type) => node(type), createText: (text) => node('#text', text), createComment: (text) => node('#comment', text),
    setText: (el, text) => { el.text = text }, setElementText: (el, text) => { el.text = text; el.children = [] },
    patchProp(el, key, old, value) { el.props[key] = value; if (key === 'value') { el.value = value; el._value = value } if (key === 'type') el.typeAttribute = value },
    insert(el, parent, anchor) { if (el.parent) el.parent.children.splice(el.parent.children.indexOf(el), 1); el.parent = parent; const i = anchor ? parent.children.indexOf(anchor) : -1; parent.children.splice(i < 0 ? parent.children.length : i, 0, el) },
    remove: (el) => el.parent?.children.splice(el.parent.children.indexOf(el), 1),
    parentNode: (el) => el.parent, nextSibling: (el) => el.parent?.children[el.parent.children.indexOf(el) + 1] || null,
  })
  const root = node('root')
  const props = reactive(values)
  const app = renderer.createApp({ render: () => h(Component, props) })
  app.component('RouterLink', { props: ['to'], setup: (props, { slots }) => () => h('a', { href: props.to }, slots.default?.()) })
  app.mount(root)
  return { root, props, stop: () => app.unmount(), find: (predicate) => descendants(root).find(predicate),
    button: (label) => descendants(root).find((el) => el.type === 'button' && content(el).trim() === label) }
}
async function flush() { await nextTick(); await new Promise((resolve) => setImmediate(resolve)); await nextTick() }
async function dispatch(el, name, value) {
  assert.ok(el)
  if (value !== undefined) el.value = value
  const event = { target: el, preventDefault() {} }
  for (const fn of el.listeners[name] || []) await fn(event)
  await el.props['on' + name[0].toUpperCase() + name.slice(1)]?.(event)
  await flush()
}
const candidate = { id: 'score', cv_id: 'cv', contact: { name: 'Alex', email: 'alex@example.com' }, filename: 'alex.pdf' }

test('one interview action queues all missing steps and prevents duplicate clicks', async () => {
  const original = globalThis.fetch, writes = []
  let queued = false, release
  globalThis.fetch = async (url, options) => {
    if (options.method === 'POST') {
      writes.push({ url, body: JSON.parse(options.body) })
      await new Promise(resolve => { release = resolve })
      queued = true
      return new Response('{}')
    }
    if (url.endsWith('/history')) return new Response(JSON.stringify(queued ? [{ id: 'run', kind: 'interview', status: 'running', stage: 'claims', total: 1, counts: { queued: 0, running: 1, succeeded: 0, failed: 0 } }] : []))
    return new Response(JSON.stringify({ entries: [], total: 0, interview_total: 2,
      ready: queued ? 0 : 1, counts: { analyzed: 1, processing: queued ? 1 : 0 }, step_counts: { qa: 1, claims: 1, scores: 1, quality: 1 } }))
  }
  const ui = mount(InterviewWorkflow, { jobId: 'job', settings: { provider: 'gemini', model: 'test' }, canProcess: true })
  try {
    await flush()
    assert.match(content(ui.root), /Fully analyzed1/)
    const button = ui.button('Analyze ready interviews (1)')
    const pending = button.props.onClick()
    await flush()
    assert.equal(button.props.disabled, true)
    await button.props.onClick()
    assert.equal(writes.length, 1)
    release()
    await pending
    await flush()
    assert.deepEqual(writes, [{ url: '/api/v1/reviews/jobs/job/interview', body: { settings: { provider: 'gemini', model: 'test' } } }])
    assert.equal(ui.button('Analyze ready interviews (1)'), undefined)
    assert.match(content(ui.root), /Active analysis runsCV claim verification/)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('workflow stepper exposes four counters and identifies the active stage', () => {
  const ui = mount(WorkflowProgress, { steps: [
    { id: 'qa', label: 'Questions', done: 3, total: 3 }, { id: 'claims', label: 'CV claims', done: 2, total: 3, running: true },
    { id: 'scores', label: 'Scoring', done: 1, total: 3 }, { id: 'quality', label: 'Quality', done: 0, total: 3 },
  ] })
  try {
    assert.equal(descendants(ui.root).filter(el => el.type === 'progress').length, 4)
    assert.match(content(ui.root), /2 \/ 3 completed/)
    assert.match(content(ui.find(el => el.props['aria-current'] === 'step')), /CV claims/)
  } finally { ui.stop() }
})

test('interview summary presents all four outcomes together and keeps absent scores unassessed', () => {
  const ui = mount(InterviewSummary, { workspace: { analyses: [
    { kind: 'qa', status: 'succeeded', result: { summary: 'Questions reviewed', pairs: [{}], coverage: [{ status: 'explored' }] } },
    { kind: 'claims', status: 'succeeded', result: { summary: 'CV reviewed', claims: [{ status: 'supported' }] } },
    { kind: 'scores', status: 'succeeded', result: { summary: 'Skills reviewed', overall_score: null } },
    { kind: 'quality', status: 'failed', error_message: 'Not enough interview evidence' },
  ] } })
  try {
    for (const label of ['Question and answer analysis', 'CV claim verification', 'Interview scoring', 'Interview quality']) assert.ok(content(ui.root).includes(label))
    assert.match(content(ui.root), /Not assessed/)
    assert.match(content(ui.root), /Not enough interview evidence/)
    assert.match(content(ui.root), /1 supported/)
  } finally { ui.stop() }
})

test('CV overview combines extraction, match, score and personal information without scaling percentages twice', () => {
  const ui = mount(CVOverview, { jobId: 'job', cv: { id: 'cv', filename: 'alex.pdf', text_status: 'ready', analysis_status: 'ready',
    sections: [{ location: 'Page 1', text: 'Python experience', method: 'text' }] },
    match: { label: 'matching', similarity: 83.5, coverage: [] }, score: { contact: candidate.contact,
      result: { total_score: 82, exceptional_highlight: 'Strong Python projects', profile: { skills: 'Python and SQL' }, dimensions: {} } } })
  try {
    for (const value of ['Alex', 'alex@example.com', 'Text extraction', 'AI summary', '83.5%', '82.0/100', 'Strong Python projects', 'Python and SQL']) assert.ok(content(ui.root).includes(value), value)
    assert.equal(ui.find(el => el.type === 'a').props.href, '/api/v1/cvs/jobs/job/files/cv/download')
    assert.match(content(ui.root), /Full extracted text/)
  } finally { ui.stop() }
})

test('admin processing limits load, validate and save with their concurrency version', async () => {
  const original = globalThis.fetch, actions = []
  globalThis.fetch = async (url, options) => {
    if (options.method === 'PUT') {
      const body = JSON.parse(options.body)
      actions.push({ url, body })
      return new Response(JSON.stringify({ ...body, version: body.version + 1 }))
    }
    return new Response(JSON.stringify({ version: 2, timeout_seconds: 75, max_attempts: 2 }))
  }
  const ui = mount(ProcessingLimits)
  try {
    await flush()
    assert.equal(ui.button('Save limits').props.disabled, true)
    const timeout = ui.find(el => el.props.id === 'processing-timeout')
    timeout.props['onUpdate:modelValue'](601)
    await flush()
    assert.equal(ui.button('Save limits').props.disabled, true)
    timeout.props['onUpdate:modelValue'](180)
    await flush()
    await dispatch(ui.find(el => el.type === 'form'), 'submit')
    assert.deepEqual(actions, [{ url: '/api/v1/admin/processing-limits', body: { version: 2, timeout_seconds: 180, max_attempts: 2 } }])
    assert.equal(ui.button('Save limits').props.disabled, true)
    assert.match(content(ui.root), /Processing limits saved/)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('global selector expands from navigation and keeps the shared selection when collapsed', async () => {
  const original = globalThis.fetch, reads = []
  globalThis.fetch = async url => {
    reads.push(url)
    return new Response(JSON.stringify(url.endsWith('/ai/providers') ? [
      { id: 'gemini', label: 'Gemini', configured: true }, { id: 'ollama', label: 'Ollama', configured: true, local: true },
    ] : [{ id: url.includes('provider=gemini') ? 'gemini-3.5-flash-lite' : 'local-model', label: 'Available model' }]))
  }
  const ai = useAISelection()
  await ai.initialize('selector-ui')
  const ui = mount(AISelector)
  try {
    await flush()
    assert.equal(ui.button('AI Provider').props['aria-expanded'], false)
    assert.equal(ui.find(el => el.props.id === 'global-ai-provider'), undefined)
    await dispatch(ui.button('AI Provider'), 'click')
    assert.equal(ui.button('AI Provider').props['aria-expanded'], true)
    assert.equal(ui.find(el => el.props.id === 'global-ai-provider').value, 'gemini')
    assert.equal(ui.find(el => el.props.id === 'global-ai-model').value, 'gemini-3.5-flash-lite')
    await dispatch(ui.find(el => el.props.id === 'global-ai-provider'), 'change', 'ollama')
    assert.equal(ai.provider.value, 'ollama')
    assert.equal(ui.find(el => el.props.id === 'global-ai-model').value, 'local-model')
    assert.match(content(ui.root), /Local model/)
    await dispatch(ui.button('Refresh'), 'click')
    assert.ok(reads.some(url => url.includes('provider=ollama&refresh=true')))
    await dispatch(ui.button('AI Provider'), 'click')
    assert.equal(ui.find(el => el.props.id === 'global-ai-model'), undefined)
    assert.equal(ai.model.value, 'local-model')
    const readCount = reads.length
    await dispatch(ui.button('AI Provider'), 'click')
    assert.equal(ui.find(el => el.props.id === 'global-ai-model').value, 'local-model')
    assert.equal(reads.length, readCount)
  } finally { ui.stop(); ai.reset(); globalThis.fetch = original }
})

test('office calendar edits common hours once and accepts a shortened weekday with inherited lunch', async () => {
  const original = globalThis.fetch
  const saved = []
  const settings = { enabled: true, timezone: 'Asia/Dhaka', range_start: '2030-01-01', range_end: '2030-01-31',
    common: { start: '09:00', end: '18:00', breaks: [{ label: 'Lunch', start: '13:00', end: '14:00' }] },
    weekly_holidays: [4, 5], weekday_overrides: [], date_overrides: [], holidays: [] }
  globalThis.fetch = async (url, options) => {
    if (options.method === 'PUT') saved.push(JSON.parse(options.body))
    return new Response(JSON.stringify({ version: saved.length, settings: saved.at(-1)?.settings || settings }), { status: 200 })
  }
  const ui = mount(OfficeCalendar)
  try {
    await flush()
    assert.equal(descendants(ui.root).filter(el => el.props.type === 'time').length, 4)
    await ui.button('Add weekday exception').props.onClick()
    await flush()
    const closes = descendants(ui.root).find(el => el.type === 'label' && content(el).startsWith('Closes')).children.find(el => el.type === 'input')
    closes.props['onUpdate:modelValue']('12:00')
    await flush()
    await dispatch(ui.find(el => el.type === 'form'), 'submit')
    assert.equal(saved.length, 1)
    assert.equal(saved[0].settings.weekday_overrides[0].end, '12:00')
    assert.equal(saved[0].settings.weekday_overrides[0].breaks, null)
    assert.deepEqual(saved[0].settings.weekly_holidays, [4, 5])
    assert.equal('week' in saved[0].settings, false)
    assert(content(ui.root).includes('Office calendar saved'))
  } finally { ui.stop(); globalThis.fetch = original }
})
test('invitation form requires recipient review and scheduling before sending selected scores', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') actions.push({ url, body: JSON.parse(options.body) })
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }), { status: 200 })
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate] })
  try {
    await flush()
    const choose = ui.find((el) => el.type === 'input' && el.props.type === 'checkbox' && el.props.onChange && el.props['aria-label'] !== 'Send invitation email')
    await dispatch(choose, 'change')
    assert.ok(ui.button('Schedule & send invitations').props.disabled)
    await dispatch(ui.find((el) => el.props.type === 'datetime-local'), 'input', '2030-01-01T10:00')
    await dispatch(ui.find((el) => el.props.type === 'url'), 'input', 'https://meet.example.com/room')
    const review = ui.find((el) => el.type === 'input' && el.props['onUpdate:modelValue'] && el.props.type === 'checkbox' && el.props['aria-label'] === 'Confirm interview details' && el.props['aria-label'] === 'Confirm interview details' && el.props['aria-label'] !== 'Send invitation email')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(ui.button('Schedule & send invitations').props.disabled, false)
    assert.ok(content(ui.root).includes('Subject: Interview invitation: Engineer'))
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions.length, 1)
    assert.deepEqual(actions[0].body.score_ids, ['score'])
    assert.equal(actions[0].body.contacts_reviewed, true)
    assert.ok(actions[0].body.scheduled_at.endsWith('Z'))
    assert.ok(content(ui.root).includes('invitations queued'))
  } finally { ui.stop(); globalThis.fetch = original }
})
test('invalid interview links explain disabled sending and both HTTP and HTTPS links enable it', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') actions.push(JSON.parse(options.body))
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }))
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate] })
  try {
    await flush()
    await dispatch(ui.find((el) => el.type === 'input' && el.props.type === 'checkbox' && el.props.onChange), 'change')
    const date = ui.find((el) => el.props.type === 'datetime-local')
    const link = ui.find((el) => el.props.type === 'url')
    await dispatch(date, 'input', '2030-01-01T10:00')
    const review = ui.find((el) => el.type === 'input' && el.props['onUpdate:modelValue'] && el.props.type === 'checkbox' && el.props['aria-label'] === 'Confirm interview details' && el.props['aria-label'] === 'Confirm interview details')
    review.checked = true
    await dispatch(review, 'change')
    await dispatch(link, 'input', 'ftp://localhost:8080/')
    const send = ui.button('Schedule & send invitations')
    assert.equal(send.props.disabled, true)
    assert.ok(send.props.title.includes('Use an HTTP or HTTPS interview link'))
    assert.equal(link.props['aria-invalid'], true)
    assert.ok(content(ui.find((el) => el.props.id === link.props['aria-describedby'])).includes('Use an HTTP or HTTPS interview link'))
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions.length, 0)
    for (const value of ['https://user:password@meet.example.com/room', 'http://user:password@localhost:8080/candidate', 'https://meet.example.com/room with spaces', 'http://localhost:0/']) {
      await dispatch(link, 'input', value)
      assert.equal(send.props.disabled, true)
      assert.equal(link.props['aria-invalid'], true)
    }
    await dispatch(link, 'input', 'https://meet.example.com/room')
    assert.equal(send.props.disabled, true)
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(send.props.disabled, false)
    assert.equal(link.props['aria-invalid'], false)
    assert.equal(send.props.title, '')
    await dispatch(link, 'input', 'http://localhost:8080/candidate')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(send.props.disabled, false)
    assert.equal(link.props['aria-invalid'], false)
    await dispatch(date, 'input', '2000-01-01T10:00')
    assert.equal(send.props.disabled, true)
    assert.equal(date.props['aria-invalid'], true)
    assert.ok(send.props.title.includes('Choose a future interview date and time'))
    await dispatch(date, 'input', '2030-01-01T10:00')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(send.props.disabled, false)
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions.length, 1)
    assert.equal(actions[0].meeting_url, 'http://localhost:8080/candidate')
  } finally { ui.stop(); globalThis.fetch = original }
})

test('unconfigured mail and historical rankings cannot enable invitation sending', async () => {
  const original = globalThis.fetch
  globalThis.fetch = async () => new Response(JSON.stringify({ configured: false, invitations: [], total: 0, reserved_cv_ids: [] }))
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate], stale: true })
  try {
    await flush()
    assert.ok(content(ui.root).includes('Email delivery is unavailable'))
    assert.equal(ui.button('Schedule & send invitations').props.disabled, true)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('select all keeps one applicant list across email modes and submits more than fifty candidates', async () => {
  const original = globalThis.fetch, actions = []
  const applicants = Array.from({ length: 60 }, (_, index) => ({ id: 'candidate-' + index, full_name: 'Candidate ' + index, email: `person${index}@example.com` }))
  const scores = applicants.map((person, index) => ({ id: 'score-' + index, cv_id: 'cv-' + index, candidate_id: person.id,
    filename: index + '.pdf', contact: { name: person.full_name, email: person.email }, result: { total_score: 80 } }))
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false } }))
    if (options.method === 'POST') actions.push({ url, body: JSON.parse(options.body) })
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }))
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: scores, manualCandidates: applicants })
  try {
    await flush()
    await ui.button('Select all').props.onClick()
    await flush()
    const rows = descendants(ui.root).filter(el => el.props.class === 'invitation-candidate')
    assert.equal(rows.length, 60)
    assert.match(content(ui.root), /60 selected/)
    await dispatch(ui.find(el => el.props.type === 'datetime-local'), 'input', '2030-01-01T10:00')
    ui.find(el => el.props['aria-label'] === 'Send invitation email').props['onUpdate:modelValue'](false)
    await flush()
    assert.deepEqual(descendants(ui.root).filter(el => el.props.class === 'invitation-candidate'), rows)
    assert.match(content(ui.root), /60 selected/)
    await dispatch(ui.find(el => el.type === 'form'), 'submit')
    assert.deepEqual(actions[0].body.candidate_ids, applicants.map(row => row.id))
    ui.find(el => el.props['aria-label'] === 'Send invitation email').props['onUpdate:modelValue'](true)
    await flush()
    await ui.button('Select all').props.onClick()
    await flush()
    const review = ui.find(el => el.props['aria-label'] === 'Confirm interview details')
    review.checked = true
    await dispatch(review, 'change')
    await dispatch(ui.find(el => el.type === 'form'), 'submit')
    assert.deepEqual(actions[1].body.score_ids, scores.map(row => row.id))
    assert(!content(ui.root).includes('Reload office calendar'))
  } finally { ui.stop(); globalThis.fetch = original }
})

test('admin page renders LangGraph Mermaid source and downloads the generated image', async () => {
  const original = globalThis.fetch
  const calls = []
  const rendered = []
  globalThis.renderTestMermaid = async (id, source) => {
    rendered.push(source)
    return '<svg xmlns="http://www.w3.org/2000/svg"></svg>'
  }
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    calls.push({ url, options })
    return new Response(JSON.stringify([{ id: 'job_description', title: 'Job description', mermaid: 'graph TD; prepare --> generate;' }]))
  }
  const ui = mount(DiagramsPage)
  try {
    await flush()
    assert.ok(ui.find((el) => el.type === 'img').props.src.startsWith('blob:'))
    assert.deepEqual(rendered, ['graph TD; prepare --> generate;'])
    assert.equal(ui.find((el) => el.type === 'a').props.download, 'job_description.svg')
    assert.ok(content(ui.root).includes('Mermaid source'))
    await dispatch(ui.button('Generate diagram'), 'click')
    assert.equal(rendered.length, 2)
    assert.equal(calls.length, 1)
    globalThis.renderTestMermaid = async () => { throw new Error('PRIVATE RENDER ERROR') }
    await dispatch(ui.button('Generate diagram'), 'click')
    assert.ok(content(ui.root).includes('Diagram could not be rendered'))
    assert.ok(!content(ui.root).includes('PRIVATE'))
    assert.equal(ui.find((el) => el.type === 'img'), undefined)
    globalThis.renderTestMermaid = async () => '<svg></svg>'
    await dispatch(ui.button('Generate diagram'), 'click')
    assert.ok(ui.find((el) => el.type === 'img'))
  } finally { ui.stop(); globalThis.fetch = original }
})
test('an older Mermaid render cannot replace a newly selected workflow', async () => {
  const original = globalThis.fetch
  let release
  globalThis.renderTestMermaid = async (id, source) => source.includes('old')
    ? new Promise((resolve) => { release = resolve })
    : '<svg>new</svg>'
  globalThis.fetch = async () => new Response(JSON.stringify([
    { id: 'old', title: 'Old', mermaid: 'graph TD; old --> end;' },
    { id: 'new', title: 'New', mermaid: 'graph TD; new --> end;' },
  ]))
  const ui = mount(DiagramsPage)
  try {
    await flush()
    const select = ui.find((el) => el.type === 'select')
    select.props['onUpdate:modelValue']('new')
    await flush()
    const currentUrl = ui.find((el) => el.type === 'img').props.src
    release('<svg>old</svg>')
    await flush()
    assert.equal(ui.find((el) => el.type === 'img').props.src, currentUrl)
    assert.equal(ui.find((el) => el.type === 'img').props.alt, 'New workflow diagram')
  } finally { ui.stop(); globalThis.fetch = original }
})


test('synthetic generation submits the optional shared email and preserves the blank default', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') {
      actions.push({ url, body: JSON.parse(options.body) })
      return new Response(JSON.stringify({ stored: 2, distribution: { matching: 1, close: 1, unrelated: 0 }, image_based: 0, set_id: 'set', files: [] }))
    }
    if (url.includes('/dummy-scored')) return new Response('[]')
    return new Response(JSON.stringify([{ id: 'job', title: 'Engineer' }]))
  }
  const ui = mount(SyntheticCVPage)
  try {
    await flush()
    ui.find((el) => el.props.id === 'synthetic-job').props['onUpdate:modelValue']('job')
    await flush()
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions[0].body.email, '')
    assert.equal(ui.find((el) => el.props.id === 'synthetic-job').value, '')
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions.length, 1)
    ui.find((el) => el.props.id === 'synthetic-job').props['onUpdate:modelValue']('job')
    await dispatch(ui.find((el) => el.props.id === 'synthetic-count'), 'input', '2')
    await dispatch(ui.find((el) => el.props.id === 'synthetic-email'), 'input', ' demo@example.com ')
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions[1].body.email, 'demo@example.com')
    assert.equal(actions[1].url, '/api/v1/cvs/jobs/job/synthetic')
  } finally { ui.stop(); globalThis.fetch = original }
})

test('each invitation candidate saves a separate email and missing emails can be added before selection', async () => {
  const original = globalThis.fetch
  const actions = []
  const alex = { ...candidate, contact: { name: 'Alex', email: 'wrong@example.com', phone: '+880123' } }
  const morgan = { id: 'score-two', cv_id: 'cv-two', filename: 'morgan.pdf', contact: { name: 'Morgan', email: null } }
  const rows = [alex, morgan]
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method) {
      const body = JSON.parse(options.body)
      actions.push({ url, body, method: options.method })
      if (options.method === 'PATCH') {
        const row = url.includes('/cv-two/') ? morgan : alex
        return new Response(JSON.stringify({ ...row.contact, email: body.email, confirmed: true }))
      }
    }
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }))
  }
  let ui
  ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: rows,
    onContactSaved: (cvId, contact) => { ui.props.candidates = ui.props.candidates.map((row) => row.cv_id === cvId ? { ...row, contact } : row) },
  })
  try {
    await flush()
    const checkboxes = descendants(ui.root).filter((el) => el.props.type === 'checkbox' && el.props.onChange)
    assert.equal(checkboxes[1].props.disabled, true)
    await dispatch(checkboxes[0], 'change')
    await dispatch(ui.find((el) => el.props.type === 'datetime-local'), 'input', '2030-01-01T10:00')
    await dispatch(ui.find((el) => el.props.type === 'url'), 'input', 'http://localhost:8080/candidate')
    const review = ui.find((el) => el.props['aria-label'] === 'Confirm interview details')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(ui.button('Schedule & send invitations').props.disabled, false)
    await dispatch(ui.find((el) => el.props['aria-label'] === 'Edit email for Alex'), 'click')
    await dispatch(ui.find((el) => el.props['aria-label'] === 'Edit email for Morgan'), 'click')
    assert.equal(ui.button('Schedule & send invitations').props.disabled, true)
    assert.equal(review.props['onUpdate:modelValue'] instanceof Function, true)
    const emailForms = () => descendants(ui.root).filter((el) => el.type === 'form' && el.props.class === 'invitation-email-editor')
    assert.equal(emailForms().length, 2)
    const inputs = () => descendants(ui.root).filter((el) => el.props.type === 'email')
    await dispatch(inputs()[0], 'input', 'correct@example.com')
    await dispatch(inputs()[1], 'input', 'morgan@example.com')
    await dispatch(emailForms()[0], 'submit')
    assert.equal(actions[0].url, '/api/v1/screening/jobs/job/files/cv/contact')
    assert.deepEqual(actions[0].body, { email: 'correct@example.com' })
    assert.equal(ui.props.candidates[0].contact.phone, '+880123')
    assert.equal(ui.props.candidates[1].contact.email, null)
    assert.equal(inputs()[0].value, 'morgan@example.com')
    await dispatch(emailForms()[0], 'submit')
    assert.equal(actions[1].url, '/api/v1/screening/jobs/job/files/cv-two/contact')
    assert.equal(ui.props.candidates[1].contact.email, 'morgan@example.com')
    assert.equal(ui.button('Schedule & send invitations').props.disabled, true)
    const updatedCheckboxes = descendants(ui.root).filter((el) => el.props.type === 'checkbox' && el.props.onChange)
    assert.equal(updatedCheckboxes[1].props.disabled, false)
    await dispatch(updatedCheckboxes[1], 'change')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(ui.button('Schedule & send invitations').props.disabled, false)
    const sendForm = ui.find((el) => el.type === 'form' && el.props.class === 'stack interview-plan-form')
    await dispatch(sendForm, 'submit')
    assert.deepEqual(actions[2].body.score_ids, ['score', 'score-two'])
  } finally { ui.stop(); globalThis.fetch = original }
})

test('failed email saves retain the draft and late saves cannot change another job', async () => {
  const original = globalThis.fetch
  let release
  let slow = false
  const saved = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'PATCH') return slow ? new Promise((resolve) => { release = resolve })
      : new Response(JSON.stringify({ detail: 'Email could not be saved' }), { status: 422 })
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }))
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate], onContactSaved: (...args) => saved.push(args) })
  try {
    await flush()
    await dispatch(ui.find((el) => el.props['aria-label'] === 'Edit email for Alex'), 'click')
    await dispatch(ui.find((el) => el.props.type === 'email'), 'input', 'correct@example.com')
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.ok(content(ui.root).includes('Email could not be saved'))
    assert.equal(ui.find((el) => el.props.type === 'email').value, 'correct@example.com')
    assert.equal(ui.props.candidates[0].contact.email, 'alex@example.com')
    slow = true
    const pending = dispatch(ui.find((el) => el.type === 'form'), 'submit')
    await flush()
    ui.props.jobId = 'other-job'
    await flush()
    release(new Response(JSON.stringify({ email: 'correct@example.com' })))
    await pending
    assert.equal(saved.length, 0)
    assert.equal(ui.find((el) => el.props.type === 'email'), undefined)
  } finally { ui.stop(); globalThis.fetch = original }
})


test('candidate directory shows compact counts and a score only after filtering by job', async () => {
  const original = globalThis.fetch, calls = []
  globalThis.fetch = async (url) => {
    calls.push(url)
    if (url.includes('/candidates/directory')) return new Response(JSON.stringify({ total: 1, candidates: [{ id: 'account', full_name: 'Alex', email: 'alex@example.invalid', applications: 2, eligible_jobs: 1, appointed: 3, participated: 2, score: 80 }] }))
    return new Response(JSON.stringify([{ id: 'job', title: 'Engineer' }]))
  }
  const ui = mount(CandidatesPage)
  try {
    await flush(); await flush()
    assert(!content(ui.root).includes('Add a candidate'))
    assert(!content(ui.root).includes('CV score'))
    assert.equal(descendants(ui.root).filter((el) => el.type === 'tbody')[0].children.filter((el) => el.type === 'tr').length, 1)
    const select = ui.find((el) => el.props.id === 'candidate-job')
    select.props['onUpdate:modelValue']('job')
    select.value = 'job'
    for (const option of select.options) option.selected = option._value === 'job'
    await dispatch(select, 'change')
    await flush()
    assert(content(ui.root).includes('CV score') && content(ui.root).includes('80 / 100'))
    assert(calls.some((url) => url.includes('job_id=job')))
  } finally { ui.stop(); globalThis.fetch = original }
})


test('candidate erasure requires confirmation and submits only owned candidate records', async () => {
  const original = globalThis.fetch, writes = []
  let removed = false
  globalThis.fetch = async (url, options) => {
    if (options.method === 'DELETE') {
      writes.push(JSON.parse(options.body)); removed = true
      return new Response(null, { status: 204 })
    }
    if (url.includes('/candidates/directory')) return new Response(JSON.stringify({ total: removed ? 0 : 1, candidates: removed ? [] : [{ id: 'account', candidate_ids: ['record-1', 'record-2'], full_name: 'Fictional Alex', email: 'alex@example.invalid' }] }))
    return new Response(JSON.stringify([]))
  }
  const ui = mount(CandidatesPage)
  try {
    await flush(); await flush()
    await dispatch(ui.button('Delete data'), 'click')
    assert.equal(writes.length, 0)
    assert(content(ui.root).includes('This cannot be undone'))
    await dispatch(ui.button('Cancel'), 'click')
    assert.equal(writes.length, 0)
    await dispatch(ui.button('Delete data'), 'click')
    await dispatch(ui.button('Delete candidate records'), 'click')
    await flush()
    assert.deepEqual(writes, [{ candidate_ids: ['record-1', 'record-2'] }])
    assert(!content(ui.root).includes('Fictional Alex'))
  } finally { ui.stop(); globalThis.fetch = original }
})

test('meeting link defaults to the candidate interview list and resets to it for another job', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') actions.push(JSON.parse(options.body))
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }))
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate] })
  try {
    await flush()
    await dispatch(ui.find(el => el.type === 'input' && el.props.type === 'checkbox' && el.props.onChange), 'change')
    const link = ui.find(el => el.props.type === 'url')
    assert.equal(link.value, 'http://localhost:8080/candidate/interviews')
    await dispatch(ui.find(el => el.props.type === 'datetime-local'), 'input', '2030-01-01T10:00')
    const review = ui.find(el => el.type === 'input' && el.props['onUpdate:modelValue'] && el.props.type === 'checkbox' && el.props['aria-label'] === 'Confirm interview details' && el.props['aria-label'] === 'Confirm interview details')
    review.checked = true
    await dispatch(review, 'change')
    await dispatch(ui.find(el => el.type === 'form'), 'submit')
    assert.equal(actions[0].meeting_url, 'http://localhost:8080/candidate/interviews')
    await dispatch(link, 'input', 'https://meet.example.com/room')
    ui.props.jobId = 'another-job'
    await flush()
    await dispatch(ui.find(el => el.type === 'input' && el.props.type === 'checkbox' && el.props.onChange), 'change')
    assert.equal(ui.find(el => el.props.type === 'url').value, 'http://localhost:8080/candidate/interviews')
  } finally { ui.stop(); globalThis.fetch = original }
})

test('job-scoped dummy applications retain the job and reset count without transcript tools', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/scheduling/calendar')) return new Response(JSON.stringify({ version: 0, settings: { enabled: false, timezone: 'Asia/Dhaka', week: [], holidays: [] } }), { status: 200 })
    if (options.method === 'POST') {
      actions.push(url)
      return new Response(JSON.stringify({ stored: 1, set_id: 'set', distribution: { matching: 1, close: 0, unrelated: 0 }, credentials: [] }))
    }
    return new Response(JSON.stringify([{ id: 'job', title: 'Engineer' }]))
  }
  const ui = mount(SyntheticCVPage, { jobId: 'job' })
  try {
    await flush()
    assert.equal(ui.find(el => el.props.id === 'synthetic-job').props.disabled, true)
    assert.ok(!content(ui.root).includes('Generate dummy interview transcripts'))
    await dispatch(ui.find(el => el.type === 'form'), 'submit')
    assert.deepEqual(actions, ['/api/v1/cvs/jobs/job/synthetic'])
    assert.equal(ui.find(el => el.props.id === 'synthetic-count').value, '')
    assert.equal(ui.button('Generate dummy applications').props.disabled, true)
    assert.equal(ui.find(el => el.type === 'a' && content(el) === 'Open Applied Jobs collection').props.href, '/cv-library/job')
  } finally { ui.stop(); globalThis.fetch = original }
})

test('synthetic transcript generator selects existing sessions and clears selection after queueing', async () => {
  const original = globalThis.fetch, actions = []
  let history = []
  globalThis.fetch = async (url, options) => {
    if (url.includes('/ai/providers')) return new Response(JSON.stringify([{ id: 'ollama', label: 'Local text', configured: true }]))
    if (url.includes('/ai/models')) return new Response(JSON.stringify([{ id: 'text-model', label: 'Text model' }]))
    if (options.method === 'POST') {
      actions.push({ url, body: JSON.parse(options.body) })
      history = [{ id: 'batch', status: 'succeeded', total: 1, provider: 'ollama', model: 'text-model', counts: { queued: 0, running: 0, succeeded: 1, failed: 0 }, items: [{ id: 'item', cv_id: 'cv', filename: 'alex.pdf', round_number: 1, scenario: { coverage: 'complete', answers: 'strong', claims: 'supported' }, status: 'succeeded', stage: 'complete', attempts: 1, interview_id: 'interview' }] }]
      return new Response(JSON.stringify(history[0]))
    }
    if (url.includes('/dummy-transcript-sessions')) return new Response(JSON.stringify(!history.length && url.includes('/jobs/job/')
      ? [{ interview_id: 'interview', cv_id: 'cv', filename: 'alex.pdf', candidate_name: 'Alex', scheduled_at: '2030-01-01T09:00:00Z', total_score: 80 }] : []))
    return new Response(JSON.stringify(url.includes('/jobs/job/') ? history : []))
  }
  const ai = useAISelection()
  await ai.initialize('generator-test')
  await ai.chooseProvider('ollama')
  const updates = []
  const ui = mount(SyntheticTranscripts, { jobId: 'job', onUpdated: () => updates.push('updated') })
  try {
    await flush()
    assert(ui.find(el => el.type === 'details' && el.props.id === 'synthetic-interviews'))
    assert.equal(ui.button('Generate transcripts for 0 sessions').props.disabled, true)
    assert(actions.length === 0)
    assert.equal(ui.find(el => el.type === 'select' && el.options.some(option => option._value === 'ollama')), undefined)
    const choose = ui.find(el => el.props['aria-label'] === 'Select session interview')
    choose.checked = true
    await dispatch(choose, 'change')
    assert.equal(ui.button('Generate transcripts for 1 sessions').props.disabled, false)
    await dispatch(ui.button('Generate transcripts for 1 sessions'), 'click')
    assert.deepEqual(actions, [{ url: '/api/v1/cvs/jobs/job/dummy-transcripts', body: { interview_ids: ['interview'], provider: 'ollama', model: 'text-model', questions: 6, language: 'english', follow_ups: true } }])
    assert.equal(ui.find(el => el.type === 'a').props.href, '/interview-analysis/interview')
    assert.equal(ui.button('Generate transcripts for 0 sessions').props.disabled, true)
    assert.deepEqual(updates, ['updated'])
    ui.props.jobId = 'another-job'
    await flush()
    assert.equal(ui.find(el => el.type === 'a'), undefined)
  } finally { ui.stop(); globalThis.fetch = original }
})

test('job-scoped dummy generation reports catalog failures and ignores another jobs late result', async () => {
  const original = globalThis.fetch
  globalThis.fetch = async () => new Response(JSON.stringify({ detail: 'Catalog unavailable' }), { status: 503 })
  const failed = mount(SyntheticCVPage, { jobId: 'job' })
  let ui
  try {
    await flush()
    assert.ok(content(failed.root).includes('Catalog unavailable'))
    failed.stop()
    let release
    globalThis.fetch = async (url, options) => options.method === 'POST'
      ? new Promise(resolve => { release = resolve })
      : new Response(JSON.stringify([{ id: 'job', title: 'Engineer' }, { id: 'another-job', title: 'Designer' }]))
    ui = mount(SyntheticCVPage, { jobId: 'job' })
    await flush()
    const pending = dispatch(ui.find(el => el.type === 'form'), 'submit')
    await flush()
    ui.props.jobId = 'another-job'
    await flush()
    release(new Response(JSON.stringify({ stored: 1, set_id: 'old-set', distribution: { matching: 1, close: 0, unrelated: 0 }, credentials: [{ cv_id: 'old-cv', username: 'old-user', password: 'old-password' }] })))
    await pending
    assert.ok(!content(ui.root).includes('old-user') && !content(ui.root).includes('dummy CVs saved'))
    assert.equal(ui.find(el => el.props.id === 'synthetic-job').options.find(option => option.selected)._value, 'another-job')
  } finally { if (failed.root.children.length) failed.stop(); ui?.stop(); globalThis.fetch = original }
})

test('combined CV queue includes scoring and keeps history beneath active batches', async () => {
  const ui = mount(ProcessingQueue, { batches: [{ id: 'score', operation: 'Scoring', status: 'running', total: 2, progress: 50, counts: { ready: 1, running: 1 }, items: [] }], runs: [{ id: 'run', total: 2, status: 'completed', steps: { scoring: { passed: 2 } }, created_at: '2030-01-01' }] })
  try {
    await flush()
    const text = content(ui.root)
    assert(text.includes('Scoring') && text.includes('1/2 finished'))
    assert(text.indexOf('Processing history') > text.indexOf('Cancel batch'))
    assert.equal(descendants(ui.root).filter(row => row.type === 'summary' && content(row) === 'Processing history').length, 1)
  } finally { ui.stop() }
})
