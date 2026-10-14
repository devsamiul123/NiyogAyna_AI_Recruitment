import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, defineComponent, h, nextTick } from 'vue'

async function compile(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'), { filename: url.pathname })
  let source = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  source = source.replace(/import ['"][^'"]+\.css['"];?/g, '').replace(/Transition as /g, 'BaseTransition as ')
  for (const match of [...source.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    const dependency = name.startsWith('.') ? new URL(name.endsWith('.vue') || name.endsWith('.js') ? name : name + '.js', url) : null
    const target = dependency ? name.endsWith('.vue') ? await compile(dependency) : dependency.href : import.meta.resolve(name)
    source = source.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return 'data:text/javascript;base64,' + Buffer.from(source).toString('base64')
}
const Page = (await import(await compile(new URL('../src/features/assessments/AssessmentsPage.vue', import.meta.url)))).default
globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null })
function element(type) {
  const value = { type, tagName: type.toUpperCase(), props: {}, children: [], listeners: {}, value: '',
    getRootNode() { return globalThis.document },
    addEventListener(name, callback) { (this.listeners[name] ||= []).push(callback) }, removeEventListener() {} }
  Object.defineProperty(value, 'options', { get() { return nodes(this).filter(child => child.type === 'option') } })
  Object.defineProperty(value, 'selectedIndex', { set(index) { this.options.forEach((option, position) => { option.selected = position === index }) } })
  return value
}
const renderer = createRenderer({
  createElement: element,
  createText: text => ({ text, children: [] }), createComment: text => ({ text: '', children: [] }),
  setText: (node, text) => { node.text = text }, setElementText: (node, text) => { node.text = text; node.children = [] },
  parentNode: node => node.parent, nextSibling: node => node.parent?.children[node.parent.children.indexOf(node) + 1] || null,
  patchProp: (node, key, old, value) => { node.props[key] = value; if (key === 'value') { node.value = value; node._value = value } },
  insert(node, parent, anchor) { if (node.parent) node.parent.children.splice(node.parent.children.indexOf(node), 1); node.parent = parent; const position = parent.children.indexOf(anchor); if (position >= 0) parent.children.splice(position, 0, node); else parent.children.push(node) },
  remove(node) { const position = node?.parent?.children.indexOf(node); if (position >= 0) node.parent.children.splice(position, 1) },
})
const nodes = root => [root, ...root.children.flatMap(nodes)]
const text = root => [root.text || '', ...root.children.map(text)].join(' ')
async function settle() { for (let index = 0; index < 10; index++) { await Promise.resolve(); await nextTick() } }
function mount(api, reviewApi) {
  const calls = []
  const oldFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    calls.push({ path, options })
    const data = path.includes('/reviews/') && reviewApi ? await reviewApi(path, options) : path.includes('/batches/history') ? [] : path.includes('/reviews/') ? {
      entries: [{ id: 'round', name: 'Candidate', scheduled_at: '2026-10-14T10:00:00Z', status: 'attention', selectable: false, message: 'Complete current question and answer analysis' }], total: 1, counts: { attention: 1 },
    } : await api(path, options)
    return { ok: true, json: async () => data }
  }
  const root = { children: [] }
  const app = renderer.createApp(Page)
  app.component('RouterLink', defineComponent({ props: ['to'], setup: (props, { slots }) => () => h('a', { href: props.to }, slots.default?.()) }))
  app.mount(root)
  return { root, calls, close() { app.unmount(); globalThis.fetch = oldFetch } }
}

test('assessment UI requires a completed round and current prerequisites without auto-saving', async () => {
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : path.includes('/interviews?') ?
    [{ interview_id: 'round', name: 'Candidate', scheduled_at: '2026-10-14T10:00:00Z', candidate_id: 'candidate' }] :
    { preview: null, saved: null, error: 'Complete current question and answer analysis', source_hash: null })
  try {
    await settle()
    const selects = () => nodes(view.root).filter(node => node.type === 'select')
    selects()[0].props['onUpdate:modelValue']('job')
    await settle()
    nodes(view.root).find(node => node.type === 'button' && text(node).trim() === 'View').props.onClick()
    await settle()
    assert.match(text(view.root), /Complete current question and answer analysis/)
    const save = nodes(view.root).find(node => node.type === 'button' && text(node).includes('Save assessment'))
    assert.equal(save, undefined)
    assert.ok(view.calls.every(call => !call.options.method))
    selects()[0].props['onUpdate:modelValue']('')
    await settle()
    assert.doesNotMatch(text(view.root), /Complete current question and answer analysis/)
  } finally { view.close() }
})

test('candidate comparison choices allow at most one saved round per candidate', async () => {
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : [
    { interview_id: 'one', name: 'First', candidate_id: 'same', scheduled_at: '2026-10-14T10:00:00Z', assessment_id: 'a' },
    { interview_id: 'two', name: 'First', candidate_id: 'same', scheduled_at: '2026-10-15T10:00:00Z', assessment_id: 'b' },
    { interview_id: 'three', name: 'Second', candidate_id: 'other', scheduled_at: '2026-10-14T11:00:00Z', assessment_id: 'c' },
  ])
  try {
    await settle()
    nodes(view.root).find(node => node.type === 'select').props['onUpdate:modelValue']('job')
    await settle()
    const choices = () => nodes(view.root).filter(node => node.type === 'input' && node.props.type === 'checkbox' && !node.props['aria-label'])
    choices()[0].props['onUpdate:modelValue'](['one'])
    await settle()
    assert.equal(choices()[1].props.disabled, true)
    assert.equal(choices()[2].props.disabled, false)
  } finally { view.close() }
})

test('saved assessment and report controls open in a closable drawer instead of below the list', async () => {
  const result = { candidate: { name: 'Saved candidate' }, job: { id: 'job', title: 'Role', version: 1 },
    interview: { id: 'round', scheduled_at: '2030-01-01T10:00:00Z', synthetic: false },
    cv: { id: 'cv', filename: 'cv.pdf' }, cv_score: { total_score: 80, dimensions: {} }, cv_model: { provider: 'test', model: 'test' },
    qa_summary: 'Saved evidence', qa_dimensions: {}, position: 'Review', strengths: [], gaps: [], coverage: [], warnings: [],
    analyses: { qa: { result: { summary: 'Saved Q&A', coverage: [], pairs: [], warnings: [] }, source: { turns: [] } } }, provenance: {}, interview_scores: null }
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : path.includes('/interviews?') ? [] :
    { preview: null, saved: { saved_at: '2030-01-01T10:00:00Z', stale: false, result }, error: null })
  try {
    await settle()
    nodes(view.root).find(node => node.type === 'select').props['onUpdate:modelValue']('job')
    await settle()
    nodes(view.root).find(node => node.type === 'button' && text(node).trim() === 'View').props.onClick()
    await settle()
    const dialog = nodes(view.root).find(node => node.props?.role === 'dialog')
    assert.ok(dialog)
    assert.match(text(dialog), /Saved candidate/)
    assert.ok(nodes(dialog).some(node => node.props?.href === '/api/v1/assessments/interviews/round/report'))
    await nodes(dialog).find(node => node.props?.['aria-label'] === 'Close assessment details').props.onClick()
    await settle()
    assert.equal(nodes(view.root).find(node => node.props?.role === 'dialog'), undefined)
    assert.doesNotMatch(text(view.root), /Saved candidate/)
  } finally { view.close() }
})

test('compare all sends more than four mixed candidate rounds in JSON with no automatic request on load', async () => {
  const entries = Array.from({ length: 6 }, (_, index) => ({ interview_id: 'round-' + index, candidate_id: 'candidate-' + index, name: 'Candidate ' + index, scheduled_at: '2030-01-01T10:00:00Z', assessment_id: 'saved-' + index, synthetic: index % 2 === 0 }))
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : path.endsWith('/compare') ? { candidates: [], note: 'Test comparison', synthetic_warning: 'Mixed fictional and real interviews' } : entries)
  try {
    await settle()
    nodes(view.root).find(node => node.type === 'select').props['onUpdate:modelValue']('job')
    await settle()
    assert.equal(view.calls.filter(call => call.path.endsWith('/compare')).length, 0)
    await nodes(view.root).find(node => node.type === 'button' && text(node).includes('Compare all candidates (6)')).props.onClick()
    await settle()
    const sent = view.calls.find(call => call.path.endsWith('/compare'))
    assert.equal(sent.options.method, 'POST')
    assert.deepEqual(JSON.parse(sent.options.body), { interview_ids: entries.map(row => row.interview_id) })
    assert.match(text(view.root), /Mixed fictional and real interviews/)
  } finally { view.close() }
})

test('bulk assessment UI defaults to not analyzed and queues only explicit eligible selections', async () => {
  let queued = false
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : [], (path, options) => {
    if (options.method === 'POST') { queued = true; return { id: 'batch' } }
    if (path.includes('/batches/history')) return []
    const all = path.includes('status=all')
    const entries = queued ? [] : [{ id: 'ready', name: 'Ready candidate', scheduled_at: '2030-01-01T10:00:00Z', status: 'not_analyzed', selectable: true, message: 'Ready' }]
    if (all) entries.push({ id: 'saved', name: 'Already analyzed', scheduled_at: '2030-01-01T09:00:00Z', status: 'analyzed', selectable: false, message: 'Saved' })
    return { entries, total: entries.length, counts: { not_analyzed: queued ? 0 : 1, analyzed: queued ? 2 : 1 } }
  })
  try {
    await settle()
    nodes(view.root).find(node => node.type === 'select').props['onUpdate:modelValue']('job')
    await settle()
    assert.ok(view.calls.some(call => call.path.includes('status=not_analyzed')))
    assert.ok(view.calls.every(call => !call.options.method))
    const filter = nodes(view.root).find(node => node.type === 'select' && node.options.some(option => option._value === 'all'))
    filter.props['onUpdate:modelValue']('all')
    await settle()
    const choices = nodes(view.root).filter(node => node.type === 'input' && node.props.type === 'checkbox')
    assert.equal(choices.length, 1)
    assert.equal(choices[0].props['aria-label'], 'Select Ready candidate')
    choices[0].props['onUpdate:modelValue'](['ready'])
    await settle()
    await nodes(view.root).find(node => node.type === 'button' && text(node).includes('Process selected (1)')).props.onClick()
    await settle()
    const actions = view.calls.filter(call => call.options.method === 'POST')
    assert.equal(actions.length, 1)
    assert.deepEqual(JSON.parse(actions[0].options.body), { interview_ids: ['ready'], settings: null })
    assert.equal(nodes(view.root).filter(node => node.type === 'input' && node.props.type === 'checkbox').length, 0)
  } finally { view.close() }
})
