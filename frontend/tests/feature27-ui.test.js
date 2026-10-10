import assert from 'node:assert/strict'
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
  for (const match of [...code.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const target = match[1] === './mermaid.js'
      ? 'data:text/javascript;base64,' + Buffer.from('export const renderMermaid = (...args) => globalThis.renderTestMermaid(...args)').toString('base64')
      : match[1].startsWith('.') ? new URL(match[1], url).href : import.meta.resolve(match[1])
    code = code.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return (await import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))).default
}
const InvitationPanel = await compileComponent('screening/InvitationPanel.vue')
const DiagramsPage = await compileComponent('admin/DiagramsPage.vue')
const SyntheticCVPage = await compileComponent('cvs/SyntheticCVPage.vue')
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
    button: (label) => descendants(root).find((el) => el.type === 'button' && content(el) === label) }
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
test('invitation form requires recipient review and scheduling before sending selected scores', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (options.method === 'POST') actions.push({ url, body: JSON.parse(options.body) })
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }), { status: 200 })
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate] })
  try {
    await flush()
    const choose = ui.find((el) => el.type === 'input' && el.props.type === 'checkbox')
    await dispatch(choose, 'change')
    assert.ok(ui.button('Send interview invitations').props.disabled)
    await dispatch(ui.find((el) => el.props.type === 'datetime-local'), 'input', '2030-01-01T10:00')
    await dispatch(ui.find((el) => el.props.type === 'url'), 'input', 'https://meet.example.com/room')
    const review = ui.find((el) => el.type === 'input' && el.props['onUpdate:modelValue'] && el.props.type === 'checkbox')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(ui.button('Send interview invitations').props.disabled, false)
    assert.ok(content(ui.root).includes('Subject: Interview invitation: Engineer'))
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions.length, 1)
    assert.deepEqual(actions[0].body.score_ids, ['score'])
    assert.equal(actions[0].body.contacts_reviewed, true)
    assert.ok(actions[0].body.scheduled_at.endsWith('Z'))
    assert.ok(content(ui.root).includes('Invitations queued'))
  } finally { ui.stop(); globalThis.fetch = original }
})
test('invalid interview links explain disabled sending and both HTTP and HTTPS links enable it', async () => {
  const original = globalThis.fetch
  const actions = []
  globalThis.fetch = async (url, options) => {
    if (options.method === 'POST') actions.push(JSON.parse(options.body))
    return new Response(JSON.stringify({ configured: true, invitations: [], total: 0, reserved_cv_ids: [] }))
  }
  const ui = mount(InvitationPanel, { jobId: 'job', jobTitle: 'Engineer', candidates: [candidate] })
  try {
    await flush()
    await dispatch(ui.find((el) => el.type === 'input' && el.props.type === 'checkbox'), 'change')
    const date = ui.find((el) => el.props.type === 'datetime-local')
    const link = ui.find((el) => el.props.type === 'url')
    await dispatch(date, 'input', '2030-01-01T10:00')
    const review = ui.find((el) => el.type === 'input' && el.props['onUpdate:modelValue'] && el.props.type === 'checkbox')
    review.checked = true
    await dispatch(review, 'change')
    await dispatch(link, 'input', 'ftp://localhost:8080/')
    const send = ui.button('Send interview invitations')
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
    assert.equal(send.props.disabled, false)
    assert.equal(link.props['aria-invalid'], false)
    assert.equal(send.props.title, '')
    await dispatch(link, 'input', 'http://localhost:8080/candidate')
    assert.equal(send.props.disabled, false)
    assert.equal(link.props['aria-invalid'], false)
    await dispatch(date, 'input', '2000-01-01T10:00')
    assert.equal(send.props.disabled, true)
    assert.equal(date.props['aria-invalid'], true)
    assert.ok(send.props.title.includes('Choose a future interview date and time'))
    await dispatch(date, 'input', '2030-01-01T10:00')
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
    assert.equal(ui.find((el) => el.type === 'form'), undefined)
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
    if (options.method === 'POST') {
      actions.push({ url, body: JSON.parse(options.body) })
      return new Response(JSON.stringify({ stored: 2, distribution: { matching: 1, close: 1, unrelated: 0 }, image_based: 0, set_id: 'set', files: [] }))
    }
    return new Response(JSON.stringify([{ id: 'job', title: 'Engineer' }]))
  }
  const ui = mount(SyntheticCVPage)
  try {
    await flush()
    ui.find((el) => el.props.id === 'synthetic-job').props['onUpdate:modelValue']('job')
    await flush()
    await dispatch(ui.find((el) => el.type === 'form'), 'submit')
    assert.equal(actions[0].body.email, '')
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
    const checkboxes = descendants(ui.root).filter((el) => el.props.type === 'checkbox')
    assert.equal(checkboxes[1].props.disabled, true)
    await dispatch(checkboxes[0], 'change')
    await dispatch(ui.find((el) => el.props.type === 'datetime-local'), 'input', '2030-01-01T10:00')
    await dispatch(ui.find((el) => el.props.type === 'url'), 'input', 'http://localhost:8080/candidate')
    const review = ui.find((el) => el.props.type === 'checkbox' && el.props['onUpdate:modelValue'])
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(ui.button('Send interview invitations').props.disabled, false)
    await dispatch(ui.find((el) => el.props['aria-label'] === 'Edit email for Alex'), 'click')
    await dispatch(ui.find((el) => el.props['aria-label'] === 'Edit email for Morgan'), 'click')
    assert.equal(ui.button('Send interview invitations').props.disabled, true)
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
    assert.equal(ui.button('Send interview invitations').props.disabled, true)
    const updatedCheckboxes = descendants(ui.root).filter((el) => el.props.type === 'checkbox')
    assert.equal(updatedCheckboxes[1].props.disabled, false)
    await dispatch(updatedCheckboxes[1], 'change')
    review.checked = true
    await dispatch(review, 'change')
    assert.equal(ui.button('Send interview invitations').props.disabled, false)
    const sendForm = ui.find((el) => el.type === 'form' && el.props.class === 'stack')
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
