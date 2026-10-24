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
const Publishing = await component('jobs/publishing/PublishingPage')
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

test('publishing preview uses selected platform and explicit publish with current version', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    if (path.includes('posting-preview')) return response({ text: path.includes('bluesky') ? 'Developer\n\nhttps://internal.test/apply' : 'Full JD\n\nhttps://internal.test/apply', configured: true, application_url: 'https://internal.test/apply', character_count: 50, character_limit: path.includes('bluesky') ? 300 : null })
    if (path.includes('/postings') || path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', approved_version: 2, current_version: 2, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    assert.equal(calls.some(call => call.options.method === 'POST'), false)
    await dispatch(ui.find(node => node.props.id === 'posting-platform'), 'change', 'bluesky')
    assert.equal(ui.find(node => node.props.id === 'posting-text').value, 'Developer\n\nhttps://internal.test/apply')
    assert.ok(content(ui.root).includes('50/300 characters'))
    await dispatch(ui.find(node => node.type === 'button' && content(node) === 'Publish to Bluesky'), 'click')
    const publish = calls.find(call => call.options.method === 'POST')
    assert.deepEqual(JSON.parse(publish.options.body), { platform: 'bluesky', base_version: 2 })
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

test('publishing detects the browser address and saves form and origin only on explicit save', async t => {
  const calls = []
  const previousWindow = globalThis.window
  globalThis.window = { location: { origin: 'http://192.168.5.20:8080' } }
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    if (path.includes('posting-preview')) return response({ text: 'Full JD', configured: true, application_url: 'https://internal.test/apply' })
    if (path.includes('/postings') || path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', approved_version: 2, current_version: 2, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    await dispatch(ui.find(node => node.props.id === 'google-form-url'), 'input', 'https://forms.gle/example')
    await dispatch(ui.find(node => node.type === 'button' && content(node) === 'Detect current address'), 'click')
    assert.equal(ui.find(node => node.props.id === 'application-origin').value, 'http://192.168.5.20:8080')
    assert.equal(calls.some(call => call.options.method === 'PUT'), false)
    await dispatch(ui.find(node => node.type === 'form'), 'submit')
    const saved = calls.find(call => call.options.method === 'PUT')
    assert.equal(saved.path, '/api/v1/jobs/' + id + '/application-links')
    assert.deepEqual(JSON.parse(saved.options.body), { base_version: 2, google_form_url: 'https://forms.gle/example', application_base_url: 'http://192.168.5.20:8080' })
  } finally { ui.stop(); globalThis.window = previousWindow }
})

test('post body reflects draft links immediately and requires saving before publication', async t => {
  const calls = []
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    if (path.includes('posting-preview')) return response({ text: 'Saved body', configured: true, application_url: 'https://internal.test/apply', default_origin: 'https://internal.test' })
    if (path.includes('/postings') || path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', description: 'Full job description', approved_version: 2, current_version: 2, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    await dispatch(ui.find(node => node.props.id === 'google-form-url'), 'input', 'https://forms.gle/newForm')
    await dispatch(ui.find(node => node.props.id === 'application-origin'), 'input', 'http://192.168.4.10:8080')
    const body = ui.find(node => node.props.id === 'posting-text').value
    assert.ok(body.includes('Full job description'))
    assert.ok(body.includes('http://192.168.4.10:8080/apply?job=' + id))
    assert.ok(body.includes('Google Form: https://forms.gle/newForm'))
    assert.equal(calls.some(call => call.options.method === 'PUT'), false)
    assert.ok(ui.find(node => node.type === 'button' && content(node) === 'Publish to Blogger').props.disabled)
    await dispatch(ui.find(node => node.props.id === 'google-form-url'), 'input', '')
    assert.equal(ui.find(node => node.props.id === 'posting-text').value.includes('newForm'), false)
  } finally { ui.stop() }
})

test('form edit link detects upload questions and saves the selected question without displaying its path', async t => {
  const calls = []
  const edit = 'https://docs.google.com/forms/d/editable/edit'
  const responder = 'https://docs.google.com/forms/d/e/public/viewform'
  let linked = false
  t.mock.method(globalThis, 'fetch', async (path, options) => {
    calls.push({ path, options })
    if (path.includes('google-form/discover')) return response({ responder_url: responder, questions: [
      { question_id: 'cv', title: 'Upload CV', available: true, folder_id: 'private-cv-folder' },
      { question_id: 'cover', title: 'Cover letter', available: true, folder_id: 'private-cover-folder' }
    ] })
    if (path.includes('application-links')) { linked = true; return response({ google_form_url: responder }) }
    if (path.includes('posting-preview')) return response({ text: 'Full JD', configured: true, application_url: 'https://internal.test/apply', google_form_url: linked ? responder : null, form_connected: linked })
    if (path.includes('/postings') || path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', description: 'Full JD', current_version: 2, approved_version: 2, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    await dispatch(ui.find(node => node.props.id === 'google-form-url'), 'input', edit)
    await new Promise(resolve => setTimeout(resolve, 550))
    await flush()
    await dispatch(ui.find(node => node.props.id === 'cv-upload-question'), 'change', 'cv')
    assert.ok(ui.find(node => node.props.id === 'posting-text').value.includes(responder))
    assert.equal(content(ui.root).includes('private-cv-folder'), false)
    await dispatch(ui.find(node => node.type === 'form'), 'submit')
    const saved = calls.find(call => call.options.method === 'PUT')
    assert.equal(JSON.parse(saved.options.body).cv_upload_question_id, 'cv')
    assert.equal(ui.find(node => node.props.id === 'google-form-url').value, responder)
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

test('publishing explains missing approval or open intake even when credentials are configured', async t => {
  let saved = { id, title: 'Developer', approved_version: null, current_version: 2, score_weights: null, intake_status: 'draft' }
  t.mock.method(globalThis, 'fetch', async path => {
    if (path.includes('posting-preview')) return response({ text: 'Full JD', configured: true, application_url: 'https://internal.test/apply' })
    if (path.includes('/postings') || path.includes('/applications?')) return response([])
    return response(saved)
  })
  let ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    const button = ui.find(node => node.type === 'button' && content(node) === 'Publish to Blogger')
    assert.equal(button.props.disabled, true)
    assert.ok(button.props.title.includes('Save score weights and approve'))
    assert.ok(content(ui.find(node => node.props.id === 'publishing-requirements')).includes('Open applications'))
    assert.equal(content(ui.root).includes('Server credentials for this platform are not configured'), false)
  } finally { ui.stop() }
  saved = { ...saved, score_weights: { technical_skills: 50, relevant_experience: 30, qualifications: 20 }, approved_version: 2 }
  ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    const button = ui.find(node => node.type === 'button' && content(node) === 'Publish to Blogger')
    assert.equal(button.props.disabled, true)
    assert.equal(button.props.title, 'Click Open applications after approval.')
  } finally { ui.stop() }
})

test('publishing explains missing platform credentials after approval and intake are ready', async t => {
  t.mock.method(globalThis, 'fetch', async path => {
    if (path.includes('posting-preview')) return response({ text: 'Full JD', configured: false, application_url: 'https://internal.test/apply' })
    if (path.includes('/postings') || path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', approved_version: 2, current_version: 2, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    const button = ui.find(node => node.type === 'button' && content(node) === 'Publish to Blogger')
    assert.equal(button.props.disabled, true)
    assert.ok(button.props.title.includes('Configure Blogger credentials'))
    assert.equal(button.props['aria-describedby'], 'publishing-requirements')
  } finally { ui.stop() }
})

test('successful Blogger publication removes its publish action while Bluesky remains available', async t => {
  t.mock.method(globalThis, 'fetch', async path => {
    if (path.includes('posting-preview')) return response({ text: 'JD preview', configured: true, application_url: 'https://internal.test/apply' })
    if (path.includes('/postings')) return response([{ id: 'post', platform: 'blogger', version: 2, status: 'succeeded', post_url: 'https://example.blogspot.com/job', created_at: '2026-10-08T10:00:00Z', attempts: 1, max_attempts: 3 }])
    if (path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', approved_version: 2, current_version: 2, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try {
    assert.equal(ui.find(node => node.type === 'button' && content(node) === 'Publish to Blogger'), undefined)
    assert.ok(content(ui.root).includes('Published · Version 2'))
    assert.ok(content(ui.root).includes('already published to Blogger'))
    await dispatch(ui.find(node => node.props.id === 'posting-platform'), 'change', 'bluesky')
    assert.equal(ui.find(node => node.type === 'button' && content(node) === 'Publish to Bluesky').props.disabled, false)
  } finally { ui.stop() }
})

test('an approved new JD version can publish when only an older version was published', async t => {
  t.mock.method(globalThis, 'fetch', async path => {
    if (path.includes('posting-preview')) return response({ text: 'Updated JD', configured: true, application_url: 'https://internal.test/apply' })
    if (path.includes('/postings')) return response([{ id: 'post', platform: 'blogger', version: 2, status: 'succeeded', outdated: true, post_url: 'https://example.blogspot.com/job', created_at: '2026-10-08T10:00:00Z', attempts: 1, max_attempts: 3 }])
    if (path.includes('/applications?')) return response([])
    return response({ id, title: 'Developer', approved_version: 3, current_version: 3, intake_status: 'open' })
  })
  const ui = await mount(Publishing, '/jobs/' + id + '/publish')
  try { assert.equal(ui.find(node => node.type === 'button' && content(node) === 'Publish to Blogger').props.disabled, false) }
  finally { ui.stop() }
})
