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
const Page = (await import(await compile(new URL('../src/features/analysis_reports/assessments/AssessmentComparison.vue', import.meta.url)))).default
const Report = (await import(await compile(new URL('../src/features/analysis_reports/assessments/AssessmentReport.vue', import.meta.url)))).default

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
function mount(api, reviewApi, Component = Page, props = { jobId: 'job' }) {
  const calls = []
  const oldFetch = globalThis.fetch
  globalThis.fetch = async (path, options) => {
    calls.push({ path, options })
    const data = (path.includes('/analysis-reports/jobs/') || path.includes('/analysis-reports/batches/')) && reviewApi ? await reviewApi(path, options) : path.endsWith('/batches') ? [] : (path.includes('/analysis-reports/jobs/') || path.includes('/analysis-reports/batches/')) ? {
      entries: [{ id: 'round', name: 'Candidate', scheduled_at: '2026-10-14T10:00:00Z', status: 'attention', selectable: false, message: 'Complete current question and answer analysis' }], total: 1, counts: { attention: 1 },
    } : await api(path, options)
    return { ok: true, json: async () => data }
  }
  const root = { children: [] }
  const app = renderer.createApp(Component, props)
  app.component('RouterLink', defineComponent({ props: ['to'], setup: (props, { slots }) => () => h('a', { href: props.to }, slots.default?.()) }))
  app.mount(root)
  return { root, calls, close() { app.unmount(); globalThis.fetch = oldFetch } }
}

test('report section explains missing prerequisites without automatically saving', async () => {
  const view = mount(() => ({ preview: null, saved: null, error: 'Complete current question and answer analysis' }), null, Report, { interviewId: 'round' })
  try {
    await settle()
    assert.match(text(view.root), /Complete current question and answer analysis/)
    assert.ok(view.calls.every(call => !call.options.method))
    assert.equal(nodes(view.root).find(node => node.type === 'button'), undefined)
  } finally { view.close() }
})

test('candidate comparison permits all completed rounds for the same candidate', async () => {
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : [
    { interview_id: 'one', name: 'First', candidate_id: 'same', scheduled_at: '2026-10-14T10:00:00Z', assessment_id: 'a', comparison_ready: true },
    { interview_id: 'two', name: 'First', candidate_id: 'same', scheduled_at: '2026-10-15T10:00:00Z', assessment_id: 'b', comparison_ready: true },
    { interview_id: 'three', name: 'Second', candidate_id: 'other', scheduled_at: '2026-10-14T11:00:00Z', assessment_id: 'c', comparison_ready: true },
  ])
  try {
    await settle()
    const choices = () => nodes(view.root).filter(node => node.type === 'input' && node.props.type === 'checkbox' && !node.props['aria-label'])
    choices()[0].props['onUpdate:modelValue'](['one'])
    await settle()
    assert.equal(choices()[1].props.disabled, false)
    assert.equal(choices()[2].props.disabled, false)
  } finally { view.close() }
})

test('saved report controls and evidence are available in the combined candidate content', async () => {
  const result = { candidate: { name: 'Saved candidate' }, job: { id: 'job', title: 'Role', version: 1 },
    interview: { id: 'round', scheduled_at: '2030-01-01T10:00:00Z', synthetic: false },
    cv: { id: 'cv', filename: 'cv.pdf' }, cv_score: { total_score: 80, dimensions: {} }, cv_model: { provider: 'test', model: 'test' },
    qa_summary: 'Saved evidence', qa_dimensions: {}, position: 'Review', strengths: [], gaps: [], coverage: [], warnings: [],
    analyses: { qa: { result: { summary: 'Saved Q&A', coverage: [], pairs: [], warnings: [] }, source: { turns: [] } } }, provenance: {}, interview_scores: null }
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : path.includes('/interviews?') ? [] :
    ({ preview: null, saved: { saved_at: '2030-01-01T10:00:00Z', stale: false, result }, error: null }), null, Report, { interviewId: 'round' })
  try {
    await settle()
    assert.ok(nodes(view.root).some(node => node.props?.href === '/api/v1/analysis-reports/assessments/interviews/round/report'))
    assert.match(text(view.root), /Report ready/)
    assert.ok(nodes(view.root).some(node => node.type === 'details' && text(node).includes('Full assessment')))
    assert.equal(nodes(view.root).find(node => node.props?.role === 'dialog'), undefined)
  } finally { view.close() }
})

test('compare all sends more than four mixed candidate rounds in JSON with no automatic request on load', async () => {
  const entries = Array.from({ length: 6 }, (_, index) => ({ interview_id: 'round-' + index, candidate_id: 'candidate-' + index, name: 'Candidate ' + index, scheduled_at: '2030-01-01T10:00:00Z', assessment_id: 'saved-' + index, comparison_ready: true, synthetic: index % 2 === 0 }))
  const view = mount(path => path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }] : path.endsWith('/compare') ? { candidates: [], note: 'Test comparison', synthetic_warning: 'Mixed fictional and real interviews' } : entries)
  try {
    await settle()
    assert.equal(view.calls.filter(call => call.path.endsWith('/compare')).length, 0)
    await nodes(view.root).find(node => node.type === 'button' && text(node).includes('Compare all completed interviews (6)')).props.onClick()
    await settle()
    const sent = view.calls.find(call => call.path.endsWith('/compare'))
    assert.equal(sent.options.method, 'POST')
    assert.deepEqual(JSON.parse(sent.options.body), { interview_ids: entries.map(row => row.interview_id) })
    assert.match(text(view.root), /Mixed fictional and real interviews/)
  } finally { view.close() }
})

test('select all includes 24 complete rounds across 11 candidates and excludes partial reports', async () => {
  const entries = Array.from({ length: 24 }, (_, index) => ({ interview_id: 'round-' + index,
    candidate_id: 'candidate-' + index % 11, name: 'Candidate ' + index % 11,
    scheduled_at: '2030-01-01T10:00:00Z', assessment_id: 'saved-' + index, comparison_ready: true }))
  const view = mount(path => path.endsWith('/compare') ? { candidates: [], note: 'Compared completed rounds' } :
    [...entries, { interview_id: 'partial', candidate_id: 'partial', name: 'Incomplete', assessment_id: 'saved-partial', comparison_ready: false }])
  try {
    await settle()
    await nodes(view.root).find(node => node.type === 'button' && text(node).includes('Select all completed interviews')).props.onClick()
    await settle()
    assert.match(text(view.root), /24 selected/)
    const choices = nodes(view.root).filter(node => node.type === 'input' && node.props.type === 'checkbox')
    assert.equal(choices.length, 24)
    await nodes(view.root).find(node => node.type === 'button' && text(node).includes('Compare selected (24)')).props.onClick()
    await settle()
    const sent = view.calls.find(call => call.path.endsWith('/compare'))
    assert.deepEqual(JSON.parse(sent.options.body).interview_ids, entries.map(row => row.interview_id))
  } finally { view.close() }
})

test('merged comparison section has no separate assessment processing action', async () => {
  const view = mount(() => [])
  try {
    await settle()
    assert.match(text(view.root), /Compare candidates/)
    assert.equal(nodes(view.root).filter(node => node.type === 'select').length, 0)
    assert.doesNotMatch(text(view.root), /Process selected|Save assessment|Choose a job/)
    assert.ok(view.calls.every(call => !call.options.method))
  } finally { view.close() }
})
