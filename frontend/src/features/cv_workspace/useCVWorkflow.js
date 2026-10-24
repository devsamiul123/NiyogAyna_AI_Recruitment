import { computed, ref } from 'vue'
import { request } from '../../shared/services/api.js'

export function useCVWorkflow(api = request, schedule = setTimeout, cancelTimer = clearTimeout) {
  const runs = ref([]), busy = ref(false), error = ref('')
  const active = computed(() => runs.value.find(run => ['queued', 'running'].includes(run.status)))
  const latest = computed(() => active.value || runs.value[0])
  let job = '', version = 0, read = 0, timer, stopped = false
  async function refresh() {
    if (!job || stopped) return
    const target = job, current = version, requestId = ++read
    cancelTimer(timer)
    try {
      const value = await api('/cv-workspace/workflows/jobs/' + target)
      if (!stopped && current === version && requestId === read) { runs.value = value; error.value = '' }
    } catch (exception) { if (!stopped && current === version && requestId === read) error.value = exception.message }
    finally { if (!stopped && current === version && requestId === read) timer = schedule(refresh, active.value ? 2000 : 8000) }
  }
  async function load(id) {
    version++; read++; cancelTimer(timer)
    job = id || ''; runs.value = []; error.value = ''
    if (job) await refresh()
  }
  async function mutate(path, body) {
    if (busy.value || !job || stopped) return false
    const target = job, current = version
    busy.value = true; error.value = ''
    try {
      await api('/cv-workspace/workflows/jobs/' + target + path, { method: 'POST', ...(body ? { body: JSON.stringify(body) } : {}) })
      if (!stopped && current === version) { await refresh(); return true }
    } catch (exception) { if (!stopped && current === version) error.value = exception.message }
    finally { busy.value = false }
    return false
  }
  function stop() { stopped = true; version++; read++; cancelTimer(timer) }
  return { runs, active, latest, busy, error, load, refresh, stop,
    start: settings => mutate('', settings), cancel: () => active.value ? mutate('/' + active.value.id + '/cancel') : false }
}
