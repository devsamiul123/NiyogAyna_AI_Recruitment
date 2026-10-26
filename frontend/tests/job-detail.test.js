import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { useAISelection } from '../src/shared/ai/useAISelection.js'

globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null })

async function compile(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'), { filename: url.pathname })
  let source = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  source = source.replace(/^import ['"][^'"]+\.css['"];?$/gm, '')
  for (const match of [...source.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const path = match[1]
    const dependency = path.startsWith('.') ? new URL(path.endsWith('.vue') || path.endsWith('.js') ? path : path + '.js', url) : null
    source = source.replace(match[0], 'from ' + JSON.stringify(!dependency ? import.meta.resolve(path) : path.endsWith('.vue') ? await compile(dependency) : dependency.href))
  }
  return 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
}

const component = async name => (await import(await compile(new URL('../src/features/jobs/workspace/' + name + '.vue', import.meta.url)))).default
const Workspace = await component('JobWorkspace')
const Weights = await component('ScoreWeightsPanel')
const Publishing = await component('PublishingPanel')

function element(type, text = '') {
  const item = { type, text, value: '', props: {}, children: [], parent: null, listeners: {},
    getRootNode() { return globalThis.document }, addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback) }, removeEventListener() {} }
  Object.defineProperty(item, 'options', { get() { return descendants(this).filter(child => child.type === 'option') } })
  return item
}
const descendants = item => item.children.flatMap(child => [child, ...descendants(child)])
const content = item => item.type === '#comment' ? '' : item.text + item.children.map(content).join('')
const response = value => new Response(JSON.stringify(value))
const job = (values = {}) => ({ id: 'job', title: 'Developer', description: '## Role\nBuild applications.', current_version: 2,
  approved_version: 2, score_weights: { technical_skills: 50, relevant_experience: 30, qualifications: 20 },
  generation_status: 'succeeded', generation_stage: 'save', generation_progress: 100, intake_status: 'open', ...values })

function mount(Component, props) {
  const renderer = createRenderer({ createElement: type => element(type), createText: text => element('#text', text), createComment: text => element('#comment', text),
    setText: (item, text) => { item.text = text }, setElementText: (item, text) => { item.text = text; item.children = [] },
    patchProp: (item, key, previous, value) => { item.props[key] = value; if (key === 'value') item.value = value },
    insert(item, parent, anchor) { if (item.parent) item.parent.children.splice(item.parent.children.indexOf(item), 1); item.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; parent.children.splice(index < 0 ? parent.children.length : index, 0, item) },
    remove: item => item.parent?.children.splice(item.parent.children.indexOf(item), 1),
    parentNode: item => item.parent, nextSibling: item => item.parent?.children[item.parent.children.indexOf(item) + 1] || null })
  const root = element('root')
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/jobs/:jobId', component: { render: () => h('div') } }, { path: '/jobs/:jobId/edit', component: { render: () => h('div') } }, { path: '/jobs/:jobId/feasibility', component: { render: () => h('div') } }] })
  const app = renderer.createApp({ render: () => h(Component, props) })
  app.use(router)
  app.mount(root)
  return { root, stop: () => app.unmount(), find: predicate => descendants(root).find(predicate),
    button: label => descendants(root).find(item => item.type === 'button' && content(item).trim() === label) }
}
async function flush() { await nextTick(); await new Promise(resolve => setImmediate(resolve)); await nextTick() }
async function dispatch(item, name, value) {
  assert.ok(item)
  if (value !== undefined) item.value = value
  const event = { target: item, preventDefault() {}, stopPropagation() {} }
  for (const listener of item.listeners[name] || []) await listener(event)
  await item.props['on' + name[0].toUpperCase() + name.slice(1)]?.(event)
  await flush()
}

test('JD workspace shows five horizontal steps, one history, and combined controls', async t => {
  t.mock.method(globalThis, 'fetch', async path => path.endsWith('/workspace')
    ? response({ history: [{ id: 'event', kind: 'intake', summary: 'Applications opened', status: 'complete', version: 2, created_at: '2026-10-26T10:00:00Z' }], postings: [], public_link: { status: 'stopped', url: '' } })
    : path.includes('posting-preview') ? response({ text: 'Developer', configured: true, application_url: 'https://example.com/apply' }) : response([]))
  const ui = mount(Workspace, { job: job(), busy: false, workspaceError: '' })
  try {
    await flush()
    assert.equal(descendants(ui.root).filter(item => item.type === 'li' && item.parent?.props.class === 'workspace-steps').length, 5)
    assert.ok(content(ui.root).includes('Generate & save JD') && content(ui.root).includes('Approve JD'))
    assert.ok(content(ui.root).includes('Open applications') && content(ui.root).includes('Start live link') && content(ui.root).includes('Publish JD'))
    assert.ok(content(ui.root).includes('Score weights') && content(ui.root).includes('Applications & publishing'))
    assert.ok(content(ui.root).includes('Applications opened'))
    assert.ok(!content(ui.root).includes('Execution messages'))
    const document = ui.find(item => item.props.class === 'panel workspace-document')
    const aside = ui.find(item => item.props.class === 'workspace-aside')
    const bottom = ui.find(item => item.props.class === 'workspace-bottom-grid')
    assert.ok(descendants(document).some(item => item.props.id === 'job-instruction'))
    assert.ok(descendants(aside).some(item => item.props.id === 'weights'))
    assert.ok(descendants(bottom).some(item => item.props.id === 'publishing'))
    assert.ok(descendants(bottom).some(item => item.props.class === 'panel workspace-history'))
    assert.ok(!content(ui.root).includes('Candidate applications'))
  } finally { ui.stop() }
})

test('a failed JD attempt marks generation as needing attention', async t => {
  t.mock.method(globalThis, 'fetch', async path => path.endsWith('/workspace')
    ? response({ history: [], postings: [], public_link: { status: 'stopped', url: '' } })
    : path.includes('posting-preview') ? response({ text: '', configured: false }) : response([]))
  const ui = mount(Workspace, { job: job({ description: '', generation_status: 'failed', generation_stage: 'failed', generation_progress: 35 }), busy: false, workspaceError: '' })
  try {
    await flush()
    const steps = descendants(ui.root).filter(item => item.type === 'li' && item.parent?.props.class === 'workspace-steps')
    assert.equal(steps.length, 5)
    assert.ok(steps[0].props.class.includes('attention'))
    assert.ok(!steps[1].props.class.includes('attention'))
  } finally { ui.stop() }
})

test('combined job history loads older activity on demand', async t => {
  const paths = []
  t.mock.method(globalThis, 'fetch', async path => {
    paths.push(path)
    if (path.includes('workspace?offset=')) return response({ history: [{ id: 'older', kind: 'jd', summary: 'Earlier JD revision', status: 'succeeded', version: 1, created_at: '2026-10-25T10:00:00Z' }], history_has_more: false })
    if (path.endsWith('/workspace')) return response({ history: [{ id: 'newer', kind: 'intake', summary: 'Applications opened', status: 'complete', version: 2, created_at: '2026-10-26T10:00:00Z' }], history_has_more: true, postings: [], public_link: { status: 'stopped', url: '' } })
    return response(path.includes('posting-preview') ? { text: '', configured: false } : [])
  })
  const ui = mount(Workspace, { job: job(), busy: false, workspaceError: '' })
  try {
    await flush()
    await dispatch(ui.button('Load older'), 'click')
    assert.ok(paths.some(path => path.includes('workspace?offset=1&limit=40')))
    assert.ok(content(ui.root).includes('Earlier JD revision'))
    assert.equal(ui.button('Load older'), undefined)
  } finally { ui.stop() }
})

test('one score edit and publishing use versioned MCP actions from the JD page', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options = {}) => {
    if (options.method === 'POST') { calls.push(JSON.parse(options.body)); return response({ message: 'Action queued.' }) }
    return response(path.includes('posting-preview') ? { text: 'Developer', configured: true, application_url: 'https://example.com/apply' } : [])
  })
  const weights = mount(Weights, { job: job({ approved_version: null }) })
  const publishing = mount(Publishing, { job: job(), workspace: { postings: [], public_link: { status: 'stopped', url: '' } } })
  try {
    await flush()
    await dispatch(weights.button('Edit'), 'click')
    await dispatch(weights.find(item => item.props.id === 'single-weight'), 'input', '60')
    await dispatch(weights.find(item => item.type === 'form'), 'submit')
    assert.deepEqual(calls[0], { action: 'edit_score_weights', base_version: 2, dimension: 'technical_skills', percentage: 60 })
    assert.ok(content(weights.root).includes('Approve JD'))
    await dispatch(publishing.button('Publish'), 'click')
    assert.deepEqual(calls[1], { action: 'publish_application', base_version: 2, platform: 'blogger' })
  } finally { weights.stop(); publishing.stop() }
})

test('instruction box sends the selected text model and current JD version', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options = {}) => {
    if (path.endsWith('/ai/providers')) return response([{ id: 'gemini', configured: true }])
    if (path.includes('/ai/models')) return response([{ id: 'gemini-3.5-flash-lite' }])
    if (options.method === 'POST') { calls.push(JSON.parse(options.body)); return response({ action: 'open_applications', message: 'Applications are open.' }) }
    if (path.endsWith('/workspace')) return response({ history: [], postings: [], public_link: { status: 'stopped', url: '' } })
    return response(path.includes('posting-preview') ? { text: 'Developer', configured: true, application_url: 'https://example.com/apply' } : [])
  })
  const ai = useAISelection()
  await ai.initialize('workspace-ui-test')
  const ui = mount(Workspace, { job: job(), busy: false, workspaceError: '' })
  try {
    await flush()
    await dispatch(ui.find(item => item.props.id === 'job-instruction'), 'input', 'Open applications')
    await dispatch(ui.find(item => item.type === 'form'), 'submit')
    assert.deepEqual(calls[0], { message: 'Open applications', provider: 'gemini', model: 'gemini-3.5-flash-lite', base_version: 2 })
    assert.ok(content(ui.root).includes('Applications are open.'))
  } finally { ui.stop(); ai.reset() }
})

test('saving a link through the JD instruction refreshes the publishing form', async t => {
  let previewReads = 0
  t.mock.method(globalThis, 'fetch', async (path, options = {}) => {
    if (path.endsWith('/ai/providers')) return response([{ id: 'gemini', configured: true }])
    if (path.includes('/ai/models')) return response([{ id: 'gemini-3.5-flash-lite' }])
    if (options.method === 'POST') return response({ action: 'save_application_links', message: 'Application links saved.' })
    if (path.includes('posting-preview')) {
      previewReads++
      return response({ text: 'Developer', configured: true, google_form_url: previewReads > 1 ? 'https://forms.gle/new-form' : '' })
    }
    return response({ history: [], postings: [], public_link: { status: 'stopped', url: '' } })
  })
  const ai = useAISelection()
  await ai.initialize('workspace-link-refresh')
  const ui = mount(Workspace, { job: job(), busy: false, workspaceError: '' })
  try {
    await flush()
    await dispatch(ui.find(item => item.props.id === 'job-instruction'), 'input', 'save Google Form https://forms.gle/new-form')
    await dispatch(ui.find(item => item.type === 'form'), 'submit')
    await flush()
    assert.ok(previewReads >= 2)
    assert.equal(ui.find(item => item.props.id === 'workspace-form-url').value, 'https://forms.gle/new-form')
  } finally { ui.stop(); ai.reset() }
})
