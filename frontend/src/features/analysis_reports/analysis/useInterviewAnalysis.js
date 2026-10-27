import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useInterviewAnalysis(api = request, schedule = setTimeout, cancel = clearTimeout) {
  const workspace = ref(null)
  const error = ref('')
  const loading = ref(false)
  const busy = ref(false)
  let id,
    version = 0,
    timer,
    stopped = false
  async function refresh(current = version) {
    try {
      const value = await api('/analysis-reports/interviews/' + id)
      if (current !== version || stopped) return
      workspace.value = value
      error.value = ''
      if (value.analyses.some((row) => ['queued', 'running', 'retry_wait'].includes(row.status)))
        timer = schedule(() => refresh(current), 2000)
    } catch (exception) {
      if (current === version && !stopped) {
        error.value = exception.message
        if ([401, 403, 404].includes(exception.status)) workspace.value = null
        else timer = schedule(() => refresh(current), 4000)
      }
    }
  }
  async function load(value) {
    id = value
    const current = ++version
    cancel(timer)
    workspace.value = null
    error.value = ''
    loading.value = false
    if (!id) return
    loading.value = true
    await refresh(current)
    if (current === version) loading.value = false
  }
  async function act(path, body, method = 'POST') {
    if (busy.value || !id) return false
    const target = id,
      current = version
    busy.value = true
    error.value = ''
    try {
      await api('/analysis-reports/interviews/' + target + '/' + path, { method, ...(body ? { body: JSON.stringify(body) } : {}) })
      if (current !== version || stopped) return false
      cancel(timer)
      await refresh(current)
      return true
    } catch (exception) {
      if (current === version && !stopped) {
        error.value = exception.message
        if ([401, 403, 404].includes(exception.status)) workspace.value = null
      }
      return false
    } finally {
      busy.value = false
    }
  }
  function stop() {
    stopped = true
    version++
    cancel(timer)
  }
  return {
    workspace,
    error,
    loading,
    busy,
    load,
    refresh: () => {
      cancel(timer)
      return refresh()
    },
    act,
    stop
  }
}
