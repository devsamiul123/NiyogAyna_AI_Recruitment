import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useInterviewSession(api = request, schedule = setTimeout, cancel = clearTimeout) {
  const session = ref(null)
  const error = ref('')
  const busy = ref(false)
  const loading = ref(false)
  let id = ''
  let version = 0
  let stopped = false
  let timer
  async function refresh() {
    if (!id || stopped) return
    const current = version
    try {
      const value = await api('/interviews/sessions/' + id)
      if (!stopped && current === version) { session.value = value; error.value = '' }
    } catch (exception) {
      if (!stopped && current === version) {
        error.value = exception.message
        if ([401, 403, 404].includes(exception.status)) {
          session.value = null
          id = ''
        }
      }
    } finally {
      if (!stopped && current === version) {
        loading.value = false
        if (timer) cancel(timer)
        if (id) timer = schedule(refresh, 3000)
      }
    }
  }
  async function load(sessionId) {
    version++
    if (timer) cancel(timer)
    id = sessionId
    session.value = null
    error.value = ''
    loading.value = true
    await refresh()
  }
  async function act(action) {
    if (busy.value || stopped || !id) return false
    busy.value = true
    error.value = ''
    const current = ++version
    try {
      const value = await api('/interviews/sessions/' + id + '/' + action, { method: 'POST' })
      if (stopped || current !== version) return false
      session.value = value
      return true
    } catch (exception) {
      if (!stopped && current === version) error.value = exception.message
      return false
    } finally {
      if (!stopped) busy.value = false
      if (!stopped && current === version) {
        if (timer) cancel(timer)
        timer = schedule(refresh, 3000)
      }
    }
  }
  function stop() { stopped = true; version++; if (timer) cancel(timer) }
  return { session, error, busy, loading, load, refresh, act, stop }
}
