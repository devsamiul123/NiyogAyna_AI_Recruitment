import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick, reactive } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { useAISelection } from '../src/shared/ai/useAISelection.js'

globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null })
async function compileComponent(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'), { filename: url.pathname })
  let source = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  source = source.replace(/^import ['"][^'"]+\.css['"];?$/gm, '')
  for (const match of [...source.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    let target
    if (!name.startsWith('.')) target = import.meta.resolve(name)
    else {
      const dependency = new URL(name.endsWith('.vue') || name.endsWith('.js') ? name : name + '.js', url)
      target = name.endsWith('.vue') ? await compileComponent(dependency) : dependency.href
    }
    source = source.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
}
const loadComponent = async name => (await import(await compileComponent(new URL('../src/features/jobs/' + name + '.vue', import.meta.url)))).default
const JobDetail = await loadComponent('JobDetail')
const JobEditor = await loadComponent('JobEditor')
const JobWeights = await loadComponent('JobWeights')
const JobsPage = await loadComponent('JobsPage')

function node(type, text = '') {
  const value = { type, tagName: type.toUpperCase(), text, value: '', props: {}, children: [], parent: null, listeners: {},
    getRootNode() { return globalThis.document },
    addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback) }, removeEventListener() {} }
  Object.defineProperty(value, 'options', { get() { return descendants(this).filter(child => child.type === 'option') } })
  Object.defineProperty(value, 'selectedIndex', { set(index) { this.options.forEach((option, position) => { option.selected = position === index }) } })
  return value
}

function descendants(root) {
  return root.children.flatMap(child => [child, ...descendants(child)])
}

function content(root) {
  return root.type === '#comment' ? '' : root.text + root.children.map(content).join('')
}

function mount(job, values = {}, Component = JobDetail, router = null) {
  const renderer = createRenderer({
    createElement: type => node(type), createText: text => node('#text', text), createComment: text => node('#comment', text),
    setText: (element, text) => { element.text = text }, setElementText: (element, text) => { element.text = text; element.children = [] },
    patchProp: (element, key, previous, value) => { element.props[key] = value; if (key === 'value') { element.value = value; element._value = value } if (key === 'type') element.typeAttribute = value },
    insert(element, parent, anchor) {
      if (element.parent) element.parent.children.splice(element.parent.children.indexOf(element), 1)
      element.parent = parent
      const index = anchor ? parent.children.indexOf(anchor) : -1
      parent.children.splice(index < 0 ? parent.children.length : index, 0, element)
    },
    remove(element) { element.parent?.children.splice(element.parent.children.indexOf(element), 1) },
    parentNode: element => element.parent, nextSibling: element => element.parent?.children[element.parent.children.indexOf(element) + 1] || null,
  })
  const root = node('root')
  const props = reactive([JobDetail, JobEditor, JobWeights].includes(Component) ? { job, events: [], providers: [{ id: 'ollama', label: 'Local', configured: true }, { id: 'gemini', label: 'Gemini', configured: true }], ...values } : { ...values })
  const app = renderer.createApp({ render: () => h(Component, props) })
  if (router) app.use(router)
  app.mount(root)
  return { root, props, stop: () => app.unmount(), find: predicate => descendants(root).find(predicate),
    button: label => descendants(root).find(element => element.type === 'button' && content(element).trim() === label) }
}

async function flush() {
  await nextTick()
  await new Promise(resolve => setImmediate(resolve))
  await nextTick()
}

async function dispatch(element, name, value) {
  assert.ok(element, 'Expected UI control')
  if (value !== undefined) element.value = value
  const event = { target: element, preventDefault() {}, stopPropagation() {} }
  for (const listener of element.listeners[name] || []) await listener(event)
  await element.props['on' + name[0].toUpperCase() + name.slice(1)]?.(event)
  await flush()
}

function savedJob(values = {}) {
  return { id: 'job', title: 'Saved title', description: 'Saved body', current_version: 2, approved_version: null,
    score_weights: { technical_skills: 50, relevant_experience: 30, qualifications: 20 }, generation_status: 'succeeded',
    generation_progress: 100, versions: [], generation_history: [], sources: [], ...values }
}

test('manual editor has exactly title and body fields, preserves conflicts, and supports Cancel', async () => {
  const calls = []
  const originalFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => { calls.push({ path, payload: JSON.parse(options.body) }); return new Response(JSON.stringify({ detail: 'The saved JD changed; reload it before continuing' }), { status: 409 }) }
  let cancelled = false
  const ui = mount(savedJob(), { onCancel: () => { cancelled = true } }, JobEditor)
  try {
    const form = ui.find(element => element.type === 'form')
    const fields = descendants(form).filter(element => ['input', 'textarea', 'select'].includes(element.type))
    assert.deepEqual(fields.map(field => field.props.id), ['edit-jd-title', 'edit-jd-body'])
    await dispatch(fields[0], 'input', 'My title')
    await dispatch(fields[1], 'input', 'My unsaved body')
    ui.props.job = savedJob({ current_version: 3, description: 'Concurrent edit' })
    await flush()
    await dispatch(form, 'submit')
    assert.deepEqual(calls[0].payload, { title: 'My title', description: 'My unsaved body', base_version: 2 })
    assert.equal(fields[1].value, 'My unsaved body')
    assert.ok(content(ui.root).includes('The saved JD changed'))
    await dispatch(ui.button('Cancel'), 'click')
    assert.equal(cancelled, true)
  } finally { ui.stop(); globalThis.fetch = originalFetch }
})

test('document detail is read-only and refinement uses current saved version with selected provider/model', async () => {
  const calls = []
  const originalFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    if (path.endsWith('/ai/providers')) return new Response(JSON.stringify([{ id: 'gemini', configured: true }, { id: 'ollama', configured: true }]))
    if (!options?.method || options.method === 'GET') return new Response(JSON.stringify([{ id: path.includes('gemini') ? 'cloud-model' : 'local-model', label: 'Model' }]))
    calls.push({ path, payload: options.body ? JSON.parse(options.body) : null })
    return new Response(JSON.stringify({ status: 'queued' }))
  }
  const ai = useAISelection()
  await ai.initialize('detail-test')
  ai.chooseModel('cloud-model')
  const ui = mount(savedJob({ description: '## Responsibilities\n- Maintain the full application.\n\nComplete paragraph.', missing_information: [{ kind: 'missing', message: 'Confirm salary.' }] }))
  try {
    await flush()
    assert.equal(ui.button('Edit JD'), undefined)
    assert.equal(ui.button('Delete JD'), undefined)
    assert.equal(ui.find(element => element.props.id === 'edit-jd-title'), undefined)
    assert.equal(ui.find(element => element.props.id === 'weight-technical_skills'), undefined)
    assert.ok(content(ui.root).includes('Missing or Recommended Information') && content(ui.root).includes('Confirm salary.'))
    assert.ok(ui.find(element => element.type === 'h2' && content(element) === 'Responsibilities'))
    assert.equal(ui.find(element => element.type === 'select'), undefined)
    await dispatch(ui.find(element => element.props.id === 'revision-prompt'), 'input', 'Salary: BDT 80,000')
    ui.props.job = savedJob({ current_version: 3, description: 'Latest saved body' })
    await flush()
    const form = ui.find(element => element.type === 'form')
    await dispatch(form, 'submit')
    assert.deepEqual(calls[0].payload, { prompt: 'Salary: BDT 80,000', provider: 'gemini', model: 'cloud-model', base_version: 3 })
    assert.equal(ui.find(element => element.props.id === 'revision-prompt').value, 'Salary: BDT 80,000')
    ui.props.job = savedJob({ current_version: 4, description: 'Full revised body', missing_information: [] })
    await flush()
    assert.ok(content(ui.root).includes('Full revised body'))
    await dispatch(ui.find(element => element.props.id === 'revision-prompt'), 'input', 'Clarify responsibilities')
    await ai.chooseProvider('ollama')
    await dispatch(form, 'submit')
    assert.equal(calls[1].payload.base_version, 4)
    assert.equal(calls[1].payload.prompt, 'Clarify responsibilities')
    assert.equal(calls[1].payload.provider, 'ollama')
    assert.equal(calls[1].payload.model, 'local-model')
  } finally { ui.stop(); globalThis.fetch = originalFetch }
})

test('request version history omits JD snapshots, attempts are visible, and new execution messages prepend with original numbers', async () => {
  const originalFetch = globalThis.fetch
  globalThis.fetch = async () => new Response(JSON.stringify([{ id: 'local-model', label: 'Model' }]))
  const ui = mount(savedJob({ generation: { id: 'latest', workflow: 'job_revision', attempts: 1, max_attempts: 3 }, generation_status: 'running', generation_stage: 'prepare',
    missing_information: [{ kind: 'missing', message: 'Confirm salary.' }],
    versions: [{ id: 'old-snapshot', version: 2, description: 'Unwanted old JD body' }],
    generation_history: [
      { id: 'new-request', workflow: 'job_revision', version: 3, status: 'succeeded', prompt: 'My new correction', provider: 'ollama', model: 'sample', created_at: '2026-10-08T10:00:00Z' },
      { id: 'old-request', workflow: 'job_description', version: 1, status: 'succeeded', prompt: 'Original request', provider: 'ollama', model: 'sample', created_at: '2026-10-08T09:00:00Z' },
    ],
  }), { events: [{ id: 'waiting', job_id: 'latest', sequence: 1, message: 'Waiting for the JD revision worker', stage: 'queued', created_at: '2026-10-08T09:00:00Z', attempt: 0 }] })
  try {
    await flush()
    assert.ok(content(ui.root).includes('Attempts 1/3'))
    const newEvent = { id: 'started', job_id: 'latest', sequence: 2, message: 'AI worker started', stage: 'prepare', created_at: '2026-10-08T09:01:00Z', attempt: 0 }
    ui.props.events = [newEvent, ...ui.props.events]
    await flush()
    assert.ok(content(ui.root).indexOf('AI worker started') < content(ui.root).indexOf('Waiting for the JD revision worker'))
    ui.props.events = [{ id: 'checking', job_id: 'latest', sequence: 3, message: 'Checking job requirements', stage: 'prepare', created_at: '2026-10-08T09:02:00Z', attempt: 1 }, ...ui.props.events]
    ui.props.job = { ...ui.props.job, generation: { ...ui.props.job.generation, attempts: 3 } }
    await flush()
    assert.ok(content(ui.root).includes('Attempts 3/3'))
    const messages = ui.find(element => element.props.class === 'jd-progress-messages')
    assert.deepEqual(descendants(messages).filter(element => element.type === 'li').map(element => element.props.value), [3, 2, 1])
    const workflow = ui.find(element => element.props['aria-labelledby'] === 'workflow-heading')
    const history = ui.find(element => element.props['aria-labelledby'] === 'revision-history-heading')
    const left = ui.find(element => element.props.class === 'jd-main-column')
    assert.ok(!content(left).includes('Missing or Recommended Information') && !content(left).includes('Confirm salary.'))
    const right = ui.find(element => element.props.class === 'jd-workflow-column')
    const refinement = ui.find(element => element.props.class === 'jd-refinement')
    assert.equal(refinement.parent, left.parent)
    assert.equal(refinement.parent.children.at(-1), refinement)
    assert.equal(ui.find(element => element.props.class === 'jd-document-scroll').props.tabindex, '0')
    assert.ok(content(right).includes('Missing or Recommended Information') && content(right).includes('Confirm salary.'))
    assert.ok(content(right).indexOf('Version history') < content(right).indexOf('Missing or Recommended Information'))
    assert.ok(!content(workflow).includes('Confirm salary.') && !content(history).includes('Confirm salary.'))
    assert.ok(content(history).includes('Version history') && content(history).includes('Generation requests'))
    assert.ok(content(history).indexOf('My new correction') < content(history).indexOf('Original request'))
    assert.ok(!content(ui.root).includes('Unwanted old JD body'))
    const numbers = descendants(workflow).filter(element => element.props.class === 'step-number')
    assert.deepEqual(numbers.map(content), ['1', '2', '3', '4', '5', '6', '7'])
  } finally { ui.stop(); globalThis.fetch = originalFetch }
})

test('separate weight screen validates totals and preserves input during polling', async () => {
  const ui = mount(savedJob(), {}, JobWeights)
  try {
    await dispatch(ui.find(element => element.props.id === 'weight-technical_skills'), 'input', '60')
    assert.equal(ui.button('Save score weights').props.disabled, true)
    ui.props.job = savedJob({ current_version: 3 })
    await flush()
    assert.equal(ui.find(element => element.props.id === 'weight-technical_skills').value, '60')
    assert.ok(content(ui.root).includes('Keep a copy of these weights'))
    assert.equal(ui.button('Approve saved version for publication').props.disabled, true)
  } finally { ui.stop() }
})

test('failed regeneration keeps saved document and instructions visible', async () => {
  const originalFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => options?.method === 'POST' ? new Response(JSON.stringify({ detail: 'Provider unavailable' }), { status: 503 }) : new Response(JSON.stringify(path.endsWith('/ai/providers') ? [{ id: 'gemini', configured: true }] : [{ id: 'gemini-3.5-flash-lite', label: 'Model' }]))
  await useAISelection().initialize('failed-detail-test')
  const ui = mount(savedJob())
  try {
    await flush()
    await dispatch(ui.find(element => element.props.id === 'revision-prompt'), 'input', 'My correction')
    await dispatch(ui.find(element => element.type === 'form'), 'submit')
    assert.ok(content(ui.root).includes('Saved body') && content(ui.root).includes('Provider unavailable'))
    assert.equal(ui.find(element => element.props.id === 'revision-prompt').value, 'My correction')
  } finally { ui.stop(); globalThis.fetch = originalFetch }
})

test('manual update history appears in details while the editor saves only title and body', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = async (path, options) => {
    if (options?.method === 'PATCH') {
      calls.push(JSON.parse(options.body))
      return new Response(JSON.stringify(savedJob({ current_version: 3 })))
    }
    return new Response(JSON.stringify([{ id: 'local-model', label: 'Model' }]))
  }
  const history = [{ id: 'manual', workflow: 'manual_update', version: 3, status: 'succeeded', prompt: 'Manual update', provider: null, model: null, created_at: '2026-10-08T10:00:00Z' }]
  const editor = mount(savedJob({ generation_history: history }), {}, JobEditor)
  let detail
  try {
    assert.ok(!content(editor.root).includes('Version history') && !content(editor.root).includes('Manual update'))
    await dispatch(editor.find(element => element.props.id === 'edit-jd-body'), 'input', 'Manually edited body')
    await dispatch(editor.find(element => element.type === 'form'), 'submit')
    assert.deepEqual(calls[0], { title: 'Saved title', description: 'Manually edited body', base_version: 2 })
    detail = mount(savedJob({ description: 'Manually edited body', current_version: 3, generation_history: history }))
    await flush()
    const panel = detail.find(element => element.props['aria-labelledby'] === 'revision-history-heading')
    assert.ok(content(panel).includes('Manual update') && content(panel).includes('Version 3'))
    assert.ok(!content(panel).includes('Manually edited body') && !content(panel).includes('null'))
  } finally { editor.stop(); detail?.stop(); globalThis.fetch = originalFetch }
})

function pageRouter() {
  const component = { render: () => h('div') }
  return createRouter({ history: createMemoryHistory(), routes: [
    { path: '/jobs', component },
    { path: '/jobs/new', component, meta: { jobView: 'create' } },
    { path: '/jobs/:jobId/edit', component, meta: { jobView: 'edit' } },
    { path: '/jobs/:jobId/weights', component, meta: { jobView: 'weights' } },
    { path: '/jobs/:jobId/publish', component },
    { path: '/jobs/:jobId', component },
  ] })
}

function pageFetch(calls) {
  let deleted = false
  return async (path, options) => {
    calls.push({ path, options })
    if (options?.method === 'PATCH') return new Response(JSON.stringify(savedJob({ current_version: 3 })))
    if (options?.method === 'DELETE') { deleted = true; return new Response(null, { status: 204 }) }
    if (path.endsWith('/jobs/generate')) return new Response(JSON.stringify({ id: 'job', title: 'Developer', generation_status: 'queued' }), { status: 202 })
    if (path.endsWith('/ai/providers')) return new Response(JSON.stringify([{ id: 'ollama', label: 'Local', configured: true, local: true }]))
    if (path.includes('/ai/models?')) return new Response(JSON.stringify([{ id: 'local-model', label: 'Local model' }]))
    if (path.endsWith('/jobs/company-documents')) return new Response(JSON.stringify([{ id: 'document', filename: 'Company.docx' }]))
    if (path.endsWith('/ai/worker-status')) return new Response(JSON.stringify({ online: true }))
    if (path.endsWith('/jobs?limit=20')) return new Response(JSON.stringify(deleted ? [] : [savedJob()]))
    if (path.endsWith('/jobs/job/detail')) return new Response(JSON.stringify(savedJob()))
    throw Error('Unexpected route ' + path)
  }
}

test('job list keeps actions in job details and retains explicit deletion', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = pageFetch(calls)
  const router = pageRouter()
  await router.push('/jobs')
  await router.isReady()
  const ui = mount(null, {}, JobsPage, router)
  try {
    await flush()
    assert.equal(ui.find(element => element.props.id === 'job-title'), undefined)
    const edit = ui.find(element => element.type === 'a' && content(element) === 'Edit')
    const weights = ui.find(element => element.type === 'a' && content(element) === 'Score weights')
    assert.equal(edit, undefined)
    assert.equal(weights, undefined)
    const card = ui.find(element => element.type === 'article' && element.props.class === 'job-card')
    await dispatch(card, 'click')
    assert.equal(router.currentRoute.value.path, '/jobs/job')
    assert.equal(ui.find(element => element.props.class === 'jobs-card-list'), undefined)
    assert.ok(content(ui.root).includes('Back to Jobs') && content(ui.root).includes('Saved body'))
    assert.equal(ui.find(element => element.type === 'a' && content(element) === 'Edit').props.href, '/jobs/job/edit')
    assert.equal(ui.find(element => element.type === 'a' && content(element) === 'Score weights').props.href, '/jobs/job/weights')
    await router.push('/jobs')
    await flush()
    await dispatch(ui.button('Delete'), 'click')
    assert.equal(calls.some(call => call.options?.method === 'DELETE'), false)
    await dispatch(ui.button('Confirm deletion'), 'click')
    const deletion = calls.find(call => call.options?.method === 'DELETE')
    assert.deepEqual(JSON.parse(deletion.options.body), { base_version: 2 })
    assert.ok(content(ui.root).includes('Your next hire starts here'))
  } finally { ui.stop(); globalThis.fetch = originalFetch }
})

test('dedicated creation form submits once and navigates to the progress/details screen', async () => {
  const originalFetch = globalThis.fetch
  const calls = []
  globalThis.fetch = pageFetch(calls)
  const router = pageRouter()
  await router.push('/jobs/new')
  await router.isReady()
  const ai = useAISelection()
  await ai.initialize('creation-test')
  await ai.chooseProvider('ollama')
  const ui = mount(null, {}, JobsPage, router)
  try {
    await flush()
    assert.equal(ui.find(element => element.props.class === 'jobs-card-list'), undefined)
    await dispatch(ui.find(element => element.props.id === 'job-title'), 'input', 'Developer')
    await dispatch(ui.find(element => element.props.id === 'job-requirements'), 'input', 'Build complete accessible applications')
    await dispatch(ui.find(element => element.type === 'form'), 'submit')
    const generation = calls.filter(call => call.path.endsWith('/jobs/generate'))
    assert.equal(generation.length, 1)
    assert.deepEqual(JSON.parse(generation[0].options.body), { title: 'Developer', requirements: 'Build complete accessible applications', provider: 'ollama', model: 'local-model', document_ids: null })
    assert.equal(router.currentRoute.value.path, '/jobs/job')
    assert.ok(content(ui.root).includes('Workflow progress'))
    assert.equal(ui.find(element => element.props.id === 'job-title'), undefined)
  } finally { ui.stop(); globalThis.fetch = originalFetch }
})


const PublishingPage = (await import(await compileComponent(new URL('../src/features/jobs/publishing/PublishingPage.vue', import.meta.url)))).default
const ProcessingStep = (await import(await compileComponent(new URL('../src/features/cv_workspace/collection/ProcessingStep.vue', import.meta.url)))).default
const ExtractionBatch = (await import(await compileComponent(new URL('../src/features/cv_workspace/collection/ExtractionBatch.vue', import.meta.url)))).default

test('job child screens return to the same job description, including edit cancel and save', async () => {
  const originalFetch = globalThis.fetch
  globalThis.fetch = pageFetch([])
  const router = pageRouter()
  await router.push('/jobs/job/edit')
  await router.isReady()
  const ui = mount(null, {}, JobsPage, router)
  let publishing
  try {
    await flush()
    assert.equal(ui.find(element => element.props.class === 'jobs-back').props.href, '/jobs/job')
    await dispatch(ui.button('Cancel'), 'click')
    assert.equal(router.currentRoute.value.path, '/jobs/job')
    await router.push('/jobs/job/edit')
    await flush()
    await dispatch(ui.find(element => element.type === 'form'), 'submit')
    await flush()
    assert.equal(router.currentRoute.value.path, '/jobs/job')
    await router.push('/jobs/job/weights')
    await flush()
    assert.equal(ui.find(element => element.props.class === 'jobs-back').props.href, '/jobs/job')
    await router.push('/jobs/job/publish')
    globalThis.fetch = async path => new Response(JSON.stringify(path.endsWith('/jobs/job') ? savedJob() : []))
    publishing = mount(null, {}, PublishingPage, router)
    await flush()
    assert.equal(publishing.find(element => element.props.class === 'jobs-back').props.href, '/jobs/job')
  } finally { publishing?.stop(); ui.stop(); globalThis.fetch = originalFetch }
})

test('shared CV step keeps run and failed retry separate and disables unavailable actions', async () => {
  const events = []
  const ui = mount(null, { number: '04', title: 'Semantic matching', caption: 'Compare CVs', count: 2,
    readyLabel: 'CVs ready to match', action: 'Semantic matching', retryCount: 1,
    onRun: () => events.push('run'), onRetry: () => events.push('retry') }, ProcessingStep)
  try {
    await dispatch(ui.button('Semantic matching'), 'click')
    await dispatch(ui.button('Retry failed CVs (1)'), 'click')
    assert.deepEqual(events, ['run', 'retry'])
    ui.props.disabled = true
    ui.props.retryCount = 0
    await flush()
    assert.equal(ui.button('Semantic matching').props.disabled, true)
    assert.equal(ui.button('Retry failed CVs (0)').props.disabled, true)
  } finally { ui.stop() }
})

test('semantic batch uses shared stage, progress and cancellation UI without invented per-file progress', async () => {
  let cancelled
  const ui = mount(null, { batch: { id: 'semantic', sequence: 1, operation: 'semantic', status: 'running',
    stage: 'indexing_cvs', progress: 50, total: 4, counts: { matching: 1, close: 1, unmatched: 0, failed: 0, cancelled: 0 },
    embedding_model: 'embedding-model' }, onCancel: id => { cancelled = id } }, ExtractionBatch)
  try {
    assert.ok(content(ui.root).includes('Semantic matching'))
    assert.ok(content(ui.root).includes('2 of 4 finished'))
    assert.ok(content(ui.root).includes('Indexing and matching CVs'))
    assert.equal(ui.find(element => element.type === 'progress').props.value, 50)
    assert.ok(!content(ui.root).includes('undefined') && !content(ui.root).includes('Attempt'))
    await dispatch(ui.button('Cancel batch'), 'click')
    assert.equal(cancelled, 'semantic')
  } finally { ui.stop() }
})
