import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { compileScript, parse } from '@vue/compiler-sfc'
import { createRenderer, h, nextTick } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import { useAISelection } from '../src/shared/ai/useAISelection.js'

async function compile(url) {
  const { descriptor } = parse(await readFile(url, 'utf8'))
  let code = compileScript(descriptor, { id: url.pathname, inlineTemplate: true }).content
  code = code.replace(/import ['"][^'"]+\.css['"];?/g, '').replace(/Transition as /g, 'BaseTransition as ')
  for (const match of [...code.matchAll(/from ['"]([^'"]+)['"]/g)]) {
    const name = match[1]
    const target = name.startsWith('.') ? name.endsWith('.vue') ? await compile(new URL(name, url)) : new URL(name.endsWith('.js') ? name : name + '.js', url).href : import.meta.resolve(name)
    code = code.replace(match[0], 'from ' + JSON.stringify(target))
  }
  return 'data:text/javascript;base64,' + Buffer.from(code).toString('base64')
}
const Page = (await import(await compile(new URL('../src/features/analysis_reports/AnalysisReportsPage.vue', import.meta.url)))).default
const AppliedJobs = (await import(await compile(new URL('../src/features/cv_workspace/CVWorkspacePage.vue', import.meta.url)))).default
const QAResults = (await import(await compile(new URL('../src/features/analysis_reports/analysis/QAResults.vue', import.meta.url)))).default
const ScoreResults = (await import(await compile(new URL('../src/features/analysis_reports/analysis/ScoreResults.vue', import.meta.url)))).default
const listeners = new Map()
globalThis.Document = class {}
globalThis.document = Object.assign(new Document(), { activeElement: null, body: { style: { overflow: 'auto' } },
  addEventListener(name, fn) { listeners.set(name, fn) }, removeEventListener(name) { listeners.delete(name) } })
const nodes = root => [root, ...root.children.flatMap(nodes)]
const text = root => (root.text || '') + root.children.map(text).join(' ')
function element(type, value = '') {
  const el = { type, text: value, props: {}, children: [], parent: null, value: '', tagName: type.toUpperCase(),
    focus() { document.activeElement = el }, getClientRects: () => [{}], getRootNode: () => document,
    addEventListener() {}, removeEventListener() {} }
  Object.defineProperty(el, 'options', { get: () => nodes(el).filter(child => child.type === 'option') })
  Object.defineProperty(el, 'selectedIndex', { set: index => el.options.forEach((option, position) => { option.selected = index === position }) })
  return el
}
const renderer = createRenderer({
  createElement: element, createText: value => element('#text', value), createComment: () => element('#comment'),
  setText: (el, value) => { el.text = value }, setElementText: (el, value) => { el.text = value; el.children = [] },
  patchProp: (el, name, old, value) => { el.props[name] = value; if (name === 'value') { el.value = value; el._value = value } },
  insert(el, parent, anchor) { if (el.parent) el.parent.children.splice(el.parent.children.indexOf(el), 1); el.parent = parent; const index = anchor ? parent.children.indexOf(anchor) : -1; parent.children.splice(index < 0 ? parent.children.length : index, 0, el) },
  remove: el => el.parent?.children.splice(el.parent.children.indexOf(el), 1), parentNode: el => el.parent,
  nextSibling: el => el.parent?.children[el.parent.children.indexOf(el) + 1] || null,
})
async function flush() { for (let index = 0; index < 20; index++) { await Promise.resolve(); await nextTick() } }

test('analysis findings are inside a closable drawer and failed history stays collapsed', async () => {
  const oldFetch = globalThis.fetch
  globalThis.fetch = async path => {
    const value = path.includes('/analysis-reports/interviews/') ? { job_id: 'job', candidate_name: 'Candidate', job_title: 'Role', interview_id: 'round', analyses: [{ kind: 'qa', status: 'succeeded', progress: 100, result: { summary: 'Saved findings', pairs: [], coverage: [], warnings: [] }, source: { turns: [] } }] }
      : path.includes('/jobs?') ? [{ id: 'job', title: 'Role' }]
      : path.endsWith('/batches') ? [{ id: 'batch', kind: 'qa', status: 'failed', total: 1, counts: { succeeded: 0, queued: 0, running: 0, failed: 1 }, items: [{ interview_id: 'round', error_message: 'Provider failed safely' }] }]
      : (path.includes('/analysis-reports/jobs/') || path.includes('/analysis-reports/batches/')) ? { entries: [{ id: 'round', name: 'Candidate', scheduled_at: '2030-01-01T10:00:00Z', status: 'attention', message: 'Model failed', selectable: true }], total: 1, counts: { attention: 1 } }
      : []
    return new Response(JSON.stringify(value), { status: 200 })
  }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/analysis-reports/:interviewId?', component: Page }, { path: '/interviews/:id', component: {} }] })
  await router.push('/analysis-reports/round')
  const root = element('root'), app = renderer.createApp({ render: () => h(Page) })
  app.use(router); app.mount(root)
  try {
    await flush()
    const dialog = nodes(root).find(el => el.props.role === 'dialog')
    assert(dialog && dialog.props['aria-modal'] === 'true')
    assert(text(dialog).includes('Saved findings'))
    assert(text(dialog).includes('Assessment & report'))
    assert.equal(nodes(root).filter(el => el.type === 'progress').length, 5)
    assert.equal(document.body.style.overflow, 'hidden')
    const history = nodes(root).find(el => el.type === 'details' && text(el).includes('View issues (1)'))
    assert(history && !history.props.open)
    assert(nodes(root).some(el => el.type === 'summary' && text(el) === 'Details'))
    await nodes(dialog).find(el => el.props['aria-label'] === 'Close interview details').props.onClick()
    await flush()
    assert.equal(router.currentRoute.value.path, '/analysis-reports')
    assert.equal(nodes(root).find(el => el.props.role === 'dialog'), undefined)
    assert.equal(document.body.style.overflow, 'auto')
    await router.push('/analysis-reports/round'); await flush()
    listeners.get('keydown')({ key: 'Escape', preventDefault() {} })
    await flush()
    assert.equal(router.currentRoute.value.path, '/analysis-reports')
    assert.equal(nodes(root).find(el => el.props.role === 'dialog'), undefined)
  } finally { app.unmount(); globalThis.fetch = oldFetch }
})

test('merged analysis page selects the first job and exposes five stages without a choose-job option', async () => {
  const oldFetch = globalThis.fetch, writes = []
  globalThis.fetch = async (path, options = {}) => {
    if (options.method === 'POST') writes.push(path)
    return new Response(JSON.stringify(path.includes('/jobs?') ? [{ id: 'first', title: 'First job' }, { id: 'second', title: 'Second job' }]
      : path.endsWith('/batches') || path.includes('/analysis-reports/assessments/') ? []
      : { entries: [], total: 0, interview_total: 0, counts: {}, step_counts: {}, ready: 0 }))
  }
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/analysis-reports/:interviewId?', component: Page }] })
  await router.push('/analysis-reports')
  const root = element('root'), app = renderer.createApp({ render: () => h(Page) })
  app.use(router); app.mount(root)
  try {
    await flush()
    const job = nodes(root).find(el => el.type === 'select' && el.options.some(option => option._value === 'first'))
    assert.equal(job.options.find(option => option.selected)?._value, 'first')
    assert(!job.options.some(option => option._value === ''))
    assert.equal(nodes(root).filter(el => el.type === 'progress').length, 5)
    assert(text(root).includes('Compare candidates'))
    assert.deepEqual(writes, [])
  } finally { app.unmount(); globalThis.fetch = oldFetch }
})

test('compact Q&A shows question scores in collapsed summaries and retains answer evidence', async () => {
  const judgment = { score: 75, reason: 'Grounded reason', evidence: [] }
  const result = { summary: 'Overall interview summary', warnings: [], coverage: [{ requirement: 'Python', status: 'explored', evidence: [] }], pairs: [{
    question: 'Explain your Python project', answer: 'Built a tested API', question_evidence: [], answer_evidence: [], follow_ups: [],
    relevance: judgment, accuracy: judgment, completeness: judgment, clarity: judgment
  }] }
  const root = element('root'), app = renderer.createApp({ render: () => h(QAResults, { result, source: { turns: [] } }) })
  app.mount(root)
  try {
    await flush()
    const question = nodes(root).find(el => el.type === 'details' && String(el.props.class).includes('qa-card'))
    assert(question && !question.props.open)
    const summary = question.children.find(el => el.type === 'summary')
    assert(text(summary).includes('Explain your Python project'))
    assert(text(summary).includes('relevance: 75'))
    assert(!text(summary).includes('Built a tested API'))
    assert(text(question).includes('Built a tested API'))
    assert(text(root).includes('1 explored'))
  } finally { app.unmount() }
})

test('compact interview scores keep all dimensions visible while reasons remain expandable', async () => {
  const dimension = { score: 80, reason: 'Saved reasoning', evidence: [] }
  const result = { overall_score: 80, assessed_dimensions: 6, summary: 'Saved score overview', technical_skill: dimension, communication: dimension,
    problem_solving: dimension, response_relevance: dimension, demonstrated_experience: dimension, job_alignment: dimension }
  const root = element('root'), app = renderer.createApp({ render: () => h(ScoreResults, { result, source: { turns: [] } }) })
  app.mount(root)
  try {
    await flush()
    assert.equal(nodes(root).filter(el => el.type === 'progress').length, 6)
    const details = nodes(root).filter(el => el.type === 'details')
    assert.equal(details.length, 6)
    assert(details.every(el => !el.props.open && text(el).includes('Saved reasoning')))
    assert(text(root).includes('Saved score overview'))
  } finally { app.unmount() }
})

test('Applied Jobs opens its first job and one action starts the complete CV workflow', async () => {
  const oldFetch = globalThis.fetch, writes = [], ai = useAISelection()
  let started = false
  const stats = { total: 2, waiting_text: 2, waiting_analysis: 0, text_failed: 0, analysis_failed: 0, failed: 0, stored: 2 }
  globalThis.fetch = async (path, options = {}) => {
    if (options.method === 'POST') { writes.push({ path, body: JSON.parse(options.body) }); started = true; return new Response('{}') }
    const value = path.endsWith('/ai/providers') ? [{ id: 'gemini', label: 'Gemini', configured: true }]
      : path.includes('/ai/models') ? [{ id: 'gemini-3.5-flash-lite', label: 'Gemini' }]
      : path.includes('/cv-workspace/jobs?') ? [{ id: 'job', title: 'First job', stats }]
      : path.includes('/cv-workspace/workflows/') ? started ? [{ id: 'run', status: 'running', stage: 'text', total: 2, steps: {}, created_at: '2030-01-01T10:00:00Z' }] : []
      : path.includes('/cv-workspace/screening/jobs/') ? { job: { id: 'job', approved: true }, workflow: { total: 2, text: 0, analysis: 0, semantic: 0, matched: 0, scored: 0 }, scorable_ids: [], file_states: [], active_searches: [] }
      : path.includes('/batches?') ? { batches: [], total: 0 }
      : path.endsWith('/worker-status') ? { online: true }
      : path.endsWith('/drive') ? { configured: false }
      : { job: { id: 'job', title: 'First job' }, stats, files: [], active_batches: [], file_count: 0 }
    return new Response(JSON.stringify(value))
  }
  await ai.initialize('applied-workflow-ui')
  const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/cv-workspace/:jobId?', component: AppliedJobs }] })
  await router.push('/cv-workspace')
  const root = element('root'), app = renderer.createApp({ render: () => h(AppliedJobs) })
  app.use(router); app.mount(root)
  try {
    await flush(); await flush()
    assert.equal(router.currentRoute.value.path, '/cv-workspace/job')
    assert.equal(nodes(root).filter(el => el.type === 'progress').length, 4)
    assert(!nodes(root).some(el => String(el.props.class).split(' ').includes('cv-collections')))
    const button = nodes(root).find(el => el.type === 'button' && text(el).trim() === 'Start processing')
    assert(button && !button.props.disabled)
    assert(!nodes(root).some(el => el.type === 'button' && ['Extract text', 'Analyze saved text', 'Semantic matching', 'Score eligible CVs'].includes(text(el).trim())))
    await button.props.onClick(); await flush()
    assert.deepEqual(writes, [{ path: '/api/v1/cv-workspace/workflows/jobs/job', body: { provider: 'gemini', model: 'gemini-3.5-flash-lite' } }])
    assert(nodes(root).some(el => el.type === 'button' && text(el).trim() === 'Cancel run'))
  } finally { app.unmount(); ai.reset(); globalThis.fetch = oldFetch }
})
