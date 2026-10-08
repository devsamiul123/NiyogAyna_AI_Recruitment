import { ref } from 'vue'
import { request } from '../services/api.js'
import { activeStatuses } from '../features/ai/status.js'

export function useJobWorkspace(api = request, schedule = setTimeout, unschedule = clearTimeout) {
  const providers = ref([])
  const models = ref([])
  const documents = ref([])
  const jobs = ref([])
  const selected = ref(null)
  const events = ref([])
  const eventsHasMore = ref(false)
  const historyLoading = ref(false)
  const workerStatus = ref(null)
  const loading = ref(true)
  const detailLoading = ref(false)
  const modelsLoading = ref(false)
  const saving = ref(false)
  const error = ref('')
  const modelError = ref('')
  const connectionError = ref('')
  let timer = null
  let stopped = false
  let selection = 0
  let modelRequest = 0
  let pollRequest = 0
  let detailRequest = 0
  let eventGenerationId = null

  function mergeRows(newer = [], older = []) {
    const rows = new Map(older.map(row => [row.id, row]))
    for (const row of newer) rows.set(row.id, row)
    return [...rows.values()].sort((left, right) => new Date(right.created_at) - new Date(left.created_at) || right.id.localeCompare(left.id))
  }

  async function chooseProvider(provider, refresh = false) {
    const version = ++modelRequest
    modelsLoading.value = true
    models.value = []
    modelError.value = ''
    try {
      const result = await api('/ai/models?provider=' + encodeURIComponent(provider) + '&refresh=' + refresh)
      if (!stopped && version === modelRequest) models.value = result
    } catch (exception) {
      if (!stopped && version === modelRequest) modelError.value = exception.message
    } finally {
      if (!stopped && version === modelRequest) modelsLoading.value = false
    }
  }

  function planPoll(delay = 1000) {
    if (timer !== null) unschedule(timer)
    if (!stopped) timer = schedule(poll, delay)
  }

  async function readDetail(id, version) {
    const requestVersion = ++detailRequest
    const result = await api('/jobs/' + id + '/detail')
    const generationId = result.generation?.id || null
    const timeline = result.generation ? await api('/jobs/' + id + '/events' + (generationId ? '?generation_id=' + encodeURIComponent(generationId) : '')) : []
    if (stopped || version !== selection || requestVersion !== detailRequest) return
    if (selected.value?.id === id) {
      result.generation_history = mergeRows(result.generation_history, selected.value.generation_history)
    }
    selected.value = result
    const sameGeneration = generationId === eventGenerationId
    events.value = mergeRows(timeline, sameGeneration ? events.value : [])
    eventsHasMore.value = timeline.length === 100 || sameGeneration && events.value.length > 100 && eventsHasMore.value
    eventGenerationId = generationId
  }

  async function selectJob(id) {
    const version = ++selection
    selected.value = null
    events.value = []
    eventsHasMore.value = false
    eventGenerationId = null
    historyLoading.value = false
    error.value = ''
    detailLoading.value = Boolean(id)
    if (!id) return
    try {
      await readDetail(id, version)
      if (!stopped && version === selection && activeStatuses.has(selected.value?.generation_status)) planPoll()
    } catch (exception) {
      if (!stopped && version === selection) error.value = exception.message
    } finally {
      if (!stopped && version === selection) detailLoading.value = false
    }
  }

  async function poll() {
    timer = null
    const version = ++pollRequest
    try {
      const [records, worker] = await Promise.all([api('/jobs?limit=20'), api('/ai/worker-status')])
      if (stopped || version !== pollRequest) return
      jobs.value = records
      workerStatus.value = worker
      if (selected.value && activeStatuses.has(selected.value.generation_status)) await readDetail(selected.value.id, selection)
      connectionError.value = ''
    } catch (exception) {
      if (!stopped) connectionError.value = exception.message
    } finally {
      if (!stopped && (connectionError.value || !workerStatus.value?.online || jobs.value.some(job => activeStatuses.has(job.generation_status)) || activeStatuses.has(selected.value?.generation_status))) planPoll(connectionError.value ? 4000 : 1000)
    }
  }

  async function load() {
    loading.value = true
    error.value = ''
    try {
      const [catalog, records, companyDocuments, worker] = await Promise.all([api('/ai/providers'), api('/jobs?limit=20'), api('/jobs/company-documents'), api('/ai/worker-status')])
      if (stopped) return
      providers.value = catalog
      jobs.value = records
      documents.value = companyDocuments
      workerStatus.value = worker
      if (!worker.online || records.some(job => activeStatuses.has(job.generation_status))) planPoll()
    } catch (exception) {
      if (!stopped) error.value = exception.message
    } finally {
      if (!stopped) loading.value = false
    }
  }

  async function submit(payload) {
    if (saving.value) return null
    saving.value = true
    error.value = ''
    try {
      const job = await api('/jobs/generate', { method: 'POST', body: JSON.stringify(payload) })
      if (stopped) return null
      jobs.value = [job, ...jobs.value.filter(item => item.id !== job.id)].slice(0, 20)
      planPoll()
      return job
    } catch (exception) {
      if (!stopped) error.value = exception.message
      return null
    } finally {
      if (!stopped) saving.value = false
    }
  }

  async function retryJob() {
    if (saving.value || !selected.value) return
    const id = selected.value.id
    const version = selection
    saving.value = true
    error.value = ''
    try {
      await api('/jobs/' + id + '/retry', { method: 'POST' })
      await readDetail(id, version)
      planPoll()
    } catch (exception) {
      if (!stopped && version === selection) error.value = exception.message
    } finally {
      if (!stopped) saving.value = false
    }
  }

  async function refreshSelected(id = selected.value?.id) {
    if (!id) return
    error.value = ''
    const version = selection
    try {
      if (selected.value?.id === id) await readDetail(id, version)
      const records = await api('/jobs?limit=20')
      if (stopped || version !== selection) return
      jobs.value = records
      if (activeStatuses.has(selected.value?.generation_status)) planPoll()
    } catch (exception) {
      if (!stopped && version === selection) error.value = exception.message
    }
  }

  async function loadOlderHistory() {
    if (!selected.value || historyLoading.value) return
    error.value = ''
    const id = selected.value.id
    const version = selection
    historyLoading.value = true
    try {
      const generations = await api('/jobs/' + id + '/history?offset=' + (selected.value.generation_history?.length || 0))
      if (stopped || version !== selection) return
      selected.value = { ...selected.value, generation_history: mergeRows(generations.generation_history, selected.value.generation_history),
        generation_count: generations.generation_count }
    } catch (exception) {
      if (!stopped && version === selection) error.value = exception.message
    } finally {
      if (!stopped && version === selection) historyLoading.value = false
    }
  }

  async function loadOlderEvents() {
    if (!selected.value || historyLoading.value) return
    error.value = ''
    const id = selected.value.id
    const version = selection
    const generationId = eventGenerationId
    historyLoading.value = true
    try {
      const rows = await api('/jobs/' + id + '/events?offset=' + events.value.length + (generationId ? '&generation_id=' + encodeURIComponent(generationId) : ''))
      if (stopped || version !== selection || generationId !== eventGenerationId) return
      events.value = mergeRows(rows, events.value)
      eventsHasMore.value = rows.length === 100
    } catch (exception) {
      if (!stopped && version === selection) error.value = exception.message
    } finally {
      if (!stopped && version === selection) historyLoading.value = false
    }
  }

  function stop() {
    stopped = true
    selection++
    modelRequest++
    pollRequest++
    if (timer !== null) unschedule(timer)
  }

  return { providers, models, documents, jobs, selected, events, eventsHasMore, historyLoading, workerStatus, loading, detailLoading, modelsLoading, saving, error, modelError, connectionError, chooseProvider, selectJob, load, submit, retryJob, refreshSelected, loadOlderHistory, loadOlderEvents, stop }
}
