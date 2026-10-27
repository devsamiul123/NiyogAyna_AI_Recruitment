import assert from 'node:assert/strict'
import test from 'node:test'
import { readFile } from 'node:fs/promises'
import { createMemoryHistory, createRouter } from 'vue-router'

const source = (await readFile(new URL('../src/router/routes.js', import.meta.url), 'utf8'))
  .replace(/^import (\w+) from '[^']+\.vue'$/gm, 'const $1 = { render() { return null } }')
const { routes } = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'))

test('workspace routes and old bookmarks resolve to the same named protected pages', () => {
  const router = createRouter({ history: createMemoryHistory(), routes })
  for (const [current, previous, name, parameter] of [
    ['/cv-workspace', '/cv-library', 'cv-workspace'],
    ['/cv-workspace/job', '/cv-library/job', 'cv-workspace-job', 'jobId'],
    ['/cv-workspace/job/synthetic-applications', '/cv-library/job/dummy-applications', 'synthetic-applications', 'jobId'],
    ['/analysis-reports', '/interview-analysis', 'analysis-reports'],
    ['/analysis-reports/round', '/interview-analysis/round', 'analysis-report-details', 'interviewId'],
    ['/admin/workflow-diagrams', '/admin/diagrams', 'admin-workflow-diagrams'],
  ]) {
    const canonical = router.resolve(current), legacy = router.resolve(previous)
    assert.equal(canonical.name, name)
    assert.equal(legacy.name, name)
    assert.deepEqual(legacy.meta, canonical.meta)
    if (parameter) assert.equal(legacy.params[parameter], canonical.params[parameter])
  }
})

test('old scoring links retain the selected job and ranking view', async () => {
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push('/scoring/job?source=bookmark')
  assert.equal(router.currentRoute.value.name, 'cv-workspace-job')
  assert.deepEqual(router.currentRoute.value.query, { source: 'bookmark', view: 'ranking' })
})

test('application and invitation entry links keep their public and participant access rules', () => {
  const router = createRouter({ history: createMemoryHistory(), routes })
  assert.equal(router.resolve('/apply?job=job').meta.public, true)
  assert.equal(router.resolve('/interviews/round?access=secret').meta.interviewRoom, true)
  assert.equal(router.resolve('/candidate/interviews/round').meta.candidate, true)
  assert.equal(router.resolve('/analysis-reports/round').meta.interviewer, true)
  assert.equal(router.resolve('/jobs/job/feasibility').name, 'job-requirement-advisor')
  assert.equal(router.resolve('/jobs/job/feasibility').meta.interviewer, true)
})
