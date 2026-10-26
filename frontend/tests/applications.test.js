import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { accessRedirect, candidateReturn, loginDestination } from '../src/shared/auth/access.js'
import { clearSession } from '../src/shared/auth/useAuth.js'

globalThis.document = { activeElement: null }
globalThis.Document = class {}
globalThis.ShadowRoot = class {}
const id = '11111111-1111-4111-8111-111111111111'
async function compiled(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'), { filename: url.pathname })
  let source = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  for (const match of [...source.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    const dependency = name.startsWith('.') ? new URL(name.endsWith('.vue') || name.endsWith('.js') ? name : name + '.js', url) : null
    const target = !dependency ? import.meta.resolve(name) : name.endsWith('.vue') ? await compiled(dependency) : dependency.href
    source = source.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
}
async function component(name) { return (await import(await compiled(new URL('../src/features/' + name + '.vue', import.meta.url)))).default }
const ApplyPage = await component('candidate_portal/ApplyPage')
const CandidateJobs = await component('candidate_portal/CandidateJobsPage')
const Applications = await component('candidate_portal/ApplicationsPage')
const DriveImport = await component('cv_workspace/collection/DriveImport')
const Registration = await component('../shared/auth/RegistrationPage')
function element(type, text = '') {
  const node = { type, tagName: type.toUpperCase(), text, props: {}, children: [], parent: null, value: '', listeners: {},
    getRootNode() { return globalThis.document },
    addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback) }, removeEventListener() {} }
  Object.defineProperty(node, 'options', { get() { return descendants(this).filter(child => child.type === 'option') } })
  Object.defineProperty(node, 'selectedIndex', { set(index) { this.options.forEach((option, position) => { option.selected = position === index }) } })
  return node
}
function descendants(node) { return node.children.flatMap(child => [child, ...descendants(child)]) }
function content(node) { return node.type === '#comment' ? '' : node.text + node.children.map(content).join('') }
async function mount(Component, path, props = {}) {
  const placeholder = { render: () => h('div') }
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/apply', component: placeholder }, { path: '/login', component: placeholder }, { path: '/register', component: placeholder },
    { path: '/candidate/jobs', component: placeholder }, { path: '/candidate/jobs/:jobId', component: placeholder },
    { path: '/candidate/applications', component: placeholder }, { path: '/candidate/applications/:applicationId', component: placeholder },
    { path: '/jobs', component: placeholder }, { path: '/jobs/:jobId/publish', component: placeholder }, { path: '/jobs/:jobId/weights', component: placeholder },
  ] })
  await router.push(path)
  await router.isReady()
  const renderer = createRenderer({
    createElement: type => element(type), createText: text => element('#text', text), createComment: text => element('#comment', text),
    setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text; node.children = [] },
    patchProp: (node, key, previous, value) => { node.props[key] = value; if (key === 'value') node.value = node._value = value },
    insert(node, parent, anchor) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; parent.children.splice(index < 0 ? parent.children.length : index, 0, node) },
    remove(node) { node.parent?.children.splice(node.parent.children.indexOf(node), 1) },
    parentNode: node => node.parent, nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
  })
  const root = element('root')
  const app = renderer.createApp({ render: () => h(Component, props) })
  app.use(router)
  app.mount(root)
  try { await flush() } catch (error) { app.unmount(); throw error }
  return { root, router, stop: () => app.unmount(), find: predicate => descendants(root).find(predicate) }
}
async function flush() { await nextTick(); await new Promise(resolve => setImmediate(resolve)); await nextTick() }
async function dispatch(node, name, value) {
  assert.ok(node, 'Expected control')
  if (value !== undefined) node.value = value
  if (node.type === 'select' && value !== undefined) node.options.forEach(option => { option.selected = option._value === value })
  const event = { target: node, preventDefault() {}, stopPropagation() {} }
  for (const callback of node.listeners[name] || []) await callback(event)
  await node.props['on' + name[0].toUpperCase() + name.slice(1)]?.(event)
  await flush()
}
const response = (data, status = 200) => new Response(JSON.stringify(data), { status })

test('candidate return paths preserve linked jobs and reject unsafe or wrong-role destinations', () => {
  const next = '/candidate/jobs?job=' + id
  assert.equal(candidateReturn(next), next)
  assert.equal(loginDestination({ role: 'candidate' }, next), next)
  assert.equal(loginDestination({ role: 'interviewer' }, next), '/')
  assert.deepEqual(accessRedirect(null, { path: '/candidate/jobs', fullPath: next, meta: { candidate: true } }), { path: '/login', query: { next } })
  assert.equal(accessRedirect({ role: 'interviewer' }, { path: '/candidate/jobs', meta: { candidate: true } }), '/')
  assert.equal(accessRedirect(null, { path: '/apply', meta: { public: true } }), undefined)
  for (const value of ['//external.test', 'https://external.test', '/candidate/jobs?next=https://external.test', next + '&job=' + id, '/candidate/jobs#unsafe', ['/candidate/jobs'], '/candidate/jobs\\evil']) assert.equal(candidateReturn(value), '')
})

test('public application entry offers login and registration with retained job context without applying', async t => {
  clearSession()
  const calls = []
  t.mock.method(globalThis, 'fetch', async path => { calls.push(path); return response({ job_id: id, available: true }) })
  const ui = await mount(ApplyPage, '/apply?job=' + id)
  try {
    const login = ui.find(node => node.type === 'a' && content(node) === 'Candidate sign in')
    const register = ui.find(node => node.type === 'a' && content(node) === 'Create account')
    assert.equal(new URL(login.props.href, 'https://internal.test').searchParams.get('next'), '/candidate/jobs?job=' + id)
    assert.equal(new URL(register.props.href, 'https://internal.test').searchParams.get('next'), '/candidate/jobs?job=' + id)
    assert.deepEqual(calls, ['/api/v1/application-links/' + id])
  } finally { ui.stop() }
})
test('job selection is read-only until Apply explicitly creates an application', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    if (path.includes('/jobs?')) return response([])
    return response(options.method === 'POST' ? { id } : { id, title: 'Developer', description: '## Role\nComplete responsibilities.', application: null })
  })
  const ui = await mount(CandidateJobs, '/candidate/jobs/' + id)
  try {
    assert.ok(content(ui.root).includes('Complete responsibilities.'))
    assert.equal(calls.some(call => call.options.method === 'POST'), false)
    await dispatch(ui.find(node => node.type === 'button' && content(node) === 'Apply for this job'), 'click')
    assert.ok(calls.some(call => call.path.endsWith('/apply') && call.options.method === 'POST'))
    assert.equal(ui.router.currentRoute.value.path, '/candidate/applications/' + id)
  } finally { ui.stop() }
})

test('candidate uploads a DOCX CV and sees submitted status while extraction waits for the interviewer', async t => {
  const calls = []
  let uploaded = false
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    if (options.method === 'POST') { uploaded = true; return response({ status: 'stored' }, 202) }
    return response({ id, job_title: 'Developer', job_version: 2, intake_status: 'open', created_at: '2026-10-08T10:00:00Z', submitted_at: uploaded ? '2026-10-09T10:00:00Z' : null,
      status: uploaded ? 'submitted' : 'awaiting_cv', cv: uploaded ? { id, filename: 'cv.docx', status: 'stored', progress: 0, attempts: 0 } : null })
  })
  const ui = await mount(Applications, '/candidate/applications/' + id)
  try {
    const input = ui.find(node => node.props.id === 'application-cv')
    input.files = [new File(['synthetic DOCX'], 'cv.docx', { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })]
    await dispatch(input, 'change')
    await dispatch(ui.find(node => node.type === 'form'), 'submit')
    const upload = calls.find(call => call.options.method === 'POST')
    assert.ok(upload.options.body instanceof FormData)
    assert.equal(upload.options.headers['Content-Type'], undefined)
    assert.equal(upload.options.headers['X-Requested-With'], 'NiyogAyna')
    assert.ok(content(ui.root).includes('Stored · awaiting interviewer extraction'))
    assert.equal(content(ui.root).includes('Your application was submitted'), true)
    assert.equal(ui.find(node => node.props.id === 'application-cv'), undefined)
  } finally { ui.stop() }
})

test('Drive panel queues only explicit imports into the selected job and displays saved results', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    return response(options.method === 'POST' ? { configured: true, folder_id: 'folder', status: 'queued' } : {
      configured: true, folder_id: 'folder', status: 'completed', result: { stored: 2, duplicates: 1, known: 3, rejected: 0, files: [] }
    })
  })
  const ui = await mount(DriveImport, '/jobs', { jobId: id })
  try {
    assert.equal(calls.length, 1)
    assert.equal(calls[0].path, '/api/v1/cv-workspace/jobs/' + id + '/drive')
    assert.ok(content(ui.root).includes('2 imported'))
    await dispatch(ui.find(node => node.props.id === 'drive-folder-' + id), 'input', 'https://drive.google.com/drive/folders/new_folder')
    await dispatch(ui.find(node => node.type === 'form'), 'submit')
    assert.equal(calls.length, 2)
    assert.equal(calls[1].options.method, 'POST')
    assert.deepEqual(JSON.parse(calls[1].options.body), { folder: 'https://drive.google.com/drive/folders/new_folder' })
    assert.ok(ui.find(node => node.type === 'button').props.disabled)
    assert.ok(content(ui.root).includes('Import in progress'))
  } finally { ui.stop() }
})

test('connected Drive collection hides its path and imports through the saved server connection', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    return response({ configured: true, folder_id: 'private-folder', form: { title: 'Applications' }, status: options.method === 'POST' ? 'queued' : 'idle' })
  })
  const ui = await mount(DriveImport, '/jobs', { jobId: id })
  try {
    assert.equal(ui.find(node => node.props.id === 'drive-folder-' + id), undefined)
    assert.equal(content(ui.root).includes('private-folder'), false)
    await dispatch(ui.find(node => node.type === 'form'), 'submit')
    assert.deepEqual(JSON.parse(calls[1].options.body), {})
  } finally { ui.stop() }
})

test('registration keeps a safe job return path in sign-in navigation', async t => {
  t.mock.method(globalThis, 'fetch', async () => response({ role: 'candidate' }, 201))
  const next = '/candidate/jobs?job=' + id
  const ui = await mount(Registration, '/register?next=' + encodeURIComponent(next))
  try {
    const login = ui.find(node => node.type === 'a' && content(node) === 'Sign in')
    assert.equal(new URL(login.props.href, 'https://internal.test').searchParams.get('next'), next)
  } finally { ui.stop() }
})
