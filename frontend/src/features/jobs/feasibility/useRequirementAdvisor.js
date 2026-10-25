import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useRequirementAdvisor(api = request, schedule = setTimeout, cancel = clearTimeout) {
  const workspace = ref(null), loading = ref(false), busy = ref(''), error = ref(''), connectionError = ref(''), evidence = ref(null)
  let jobId = '', pool = 'live', epoch = 0, readVersion = 0, timer, stopped = false
  const path = () => '/jobs/' + jobId + '/feasibility'
  function poll() {
    cancel(timer)
    if (workspace.value?.readiness.active || workspace.value?.history.some(row => row.status === 'running')) {
      timer = schedule(() => refresh(), 3000)
    }
  }
  async function refresh() {
    if (!jobId || stopped) return
    const version = ++readVersion, current = epoch
    try {
      const data = await api(path() + '?pool=' + pool)
      if (stopped || current !== epoch || version !== readVersion) return
      workspace.value = data
      connectionError.value = ''
    } catch (exception) {
      if (stopped || current !== epoch || version !== readVersion) return
      connectionError.value = exception.message
      if ([401, 403, 404].includes(exception.status)) workspace.value = null
    } finally {
      if (!stopped && current === epoch && version === readVersion) { loading.value = false; poll() }
    }
  }
  async function load(id, selectedPool = 'live') {
    epoch++; readVersion++; cancel(timer)
    jobId = id || ''; pool = selectedPool
    workspace.value = evidence.value = null
    busy.value = error.value = connectionError.value = ''
    loading.value = Boolean(jobId)
    await refresh()
  }
  async function mutate(action, suffix, body, method = 'POST', timeoutMs = 15000) {
    if (busy.value || !jobId || stopped) return false
    const current = epoch
    busy.value = action; error.value = ''; readVersion++; cancel(timer)
    try {
      await api(path() + suffix, { method, timeoutMs, ...(body ? { body: JSON.stringify(body) } : {}) })
      if (stopped || current !== epoch) return false
      evidence.value = null
      await refresh()
      return true
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
      return false
    } finally {
      if (!stopped && current === epoch) { busy.value = ''; poll() }
    }
  }
  async function inspect(criterionId, offset = 0) {
    if (busy.value || !workspace.value?.snapshot_hash) return
    const current = epoch
    busy.value = 'inspect'; error.value = ''; evidence.value = null
    try {
      const page = await api(path() + '/inspect', { method: 'POST', timeoutMs: 50000,
        body: JSON.stringify({ pool, criterion_id: criterionId, snapshot_hash: workspace.value.snapshot_hash, offset, limit: 10 }) })
      if (!stopped && current === epoch) evidence.value = page
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
    } finally {
      if (!stopped && current === epoch) busy.value = ''
    }
  }
  return { workspace, loading, busy, error, connectionError, evidence, load, refresh, inspect,
    save: criteria => mutate('save', '/requirements', { criteria, base_version: workspace.value.job.current_version, revision: workspace.value.configuration?.revision || 0 }, 'PUT'),
    build: (settings, retryFailed = false) => mutate('evidence', '/evidence', { ...settings, pool, retry_failed: retryFailed }),
    cancelEvidence: () => mutate('cancel', '/evidence/cancel?pool=' + pool),
    analyze: (changes = []) => mutate('analyze', '/analyze', { pool, changes, snapshot_hash: workspace.value.snapshot_hash }, 'POST', 100000),
    review: (cvId, payload) => mutate('review', '/evidence/' + cvId, payload, 'PATCH'),
    stop() { stopped = true; epoch++; readVersion++; cancel(timer) },
  }
}
