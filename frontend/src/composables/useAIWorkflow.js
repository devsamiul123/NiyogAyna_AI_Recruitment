import { ref } from 'vue'
import { request } from '../services/api.js'
import { activeStatuses } from '../features/ai/status.js'

export function useAIWorkflow(api = request, schedule = setTimeout, unschedule = clearTimeout) {
  const providers = ref([])
  const models = ref([])
  const jobs = ref([])
  const selected = ref(null)
  const events = ref([])
  const loading = ref(true)
  const modelsLoading = ref(false)
  const saving = ref(false)
  const error = ref('')
  const modelError = ref('')
  const connectionError = ref('')
  const workerStatus = ref(null)
  let timer = null
  let stopped = false
  let modelRequest = 0
  let selectionRequest = 0

  async function chooseProvider(provider, refresh = false) {
    const version = ++modelRequest
    modelsLoading.value = true
    models.value = []
    modelError.value = ''
    try {
      const result = await api(`/ai/models?provider=${encodeURIComponent(provider)}&refresh=${refresh}`)
      if (!stopped && version === modelRequest) models.value = result
    } catch (exception) {
      if (!stopped && version === modelRequest) modelError.value = exception.message || 'Could not load models'
    } finally {
      if (version === modelRequest) modelsLoading.value = false
    }
  }

  async function selectJob(job) {
    const version = ++selectionRequest
    selected.value = job
    events.value = []
    try {
      const result = await api(`/ai/jobs/${job.id}/events`)
      if (!stopped && version === selectionRequest) events.value = result
    } catch (exception) {
      if (!stopped && version === selectionRequest) connectionError.value = exception.message || 'Could not load progress'
    }
  }

  async function refreshJobs() {
    const result = await api('/ai/jobs?limit=20')
    if (stopped) return
    jobs.value = result
    const id = selected.value?.id
    if (id) {
      const version = selectionRequest
      const current = result.find((job) => job.id === id) || await api(`/ai/jobs/${id}`)
      if (stopped || version !== selectionRequest || selected.value?.id !== id) return
      selected.value = current
      const timeline = await api(`/ai/jobs/${id}/events`)
      if (!stopped && version === selectionRequest && selected.value?.id === id) events.value = timeline
    } else if (result.length) await selectJob(result[0])
  }

  function planPoll(delay = 2000) {
    if (timer !== null) unschedule(timer)
    if (!stopped) timer = schedule(poll, delay)
  }

  async function poll() {
    timer = null
    try {
      workerStatus.value = await api('/ai/worker-status')
      await refreshJobs()
      connectionError.value = ''
    } catch (exception) {
      if (!stopped) connectionError.value = exception.message || 'Connection lost; status will reconnect automatically'
    } finally {
      if (!stopped && (connectionError.value || !workerStatus.value?.online || jobs.value.some((job) => activeStatuses.has(job.status)) || activeStatuses.has(selected.value?.status))) planPoll(connectionError.value ? 4000 : 2000)
    }
  }

  async function load() {
    stopped = false
    loading.value = true
    error.value = ''
    try {
      providers.value = await api('/ai/providers')
      workerStatus.value = await api('/ai/worker-status')
      await refreshJobs()
      connectionError.value = ''
      if (!workerStatus.value?.online || jobs.value.some((job) => activeStatuses.has(job.status))) planPoll()
    } catch (exception) {
      error.value = exception.message || 'Could not load the AI workspace'
    } finally {
      loading.value = false
    }
  }

  async function submit(payload) {
    if (saving.value) return false
    saving.value = true
    error.value = ''
    try {
      const job = await api('/ai/jobs', { method: 'POST', body: JSON.stringify(payload) })
      jobs.value = [job, ...jobs.value.filter((item) => item.id !== job.id)].slice(0, 20)
      await selectJob(job)
      planPoll()
      return true
    } catch (exception) {
      error.value = exception.message || 'Could not start the AI request'
      return false
    } finally {
      saving.value = false
    }
  }

  async function retryJob(job) {
    if (saving.value) return
    saving.value = true
    error.value = ''
    try {
      const retried = await api(`/ai/jobs/${job.id}/retry`, { method: 'POST' })
      jobs.value = jobs.value.map((item) => item.id === retried.id ? retried : item)
      await selectJob(retried)
      planPoll()
    } catch (exception) {
      error.value = exception.message || 'Could not retry the request'
    } finally {
      saving.value = false
    }
  }

  function stop() {
    stopped = true
    modelRequest++
    selectionRequest++
    if (timer !== null) unschedule(timer)
    timer = null
  }

  return { providers, models, jobs, selected, events, workerStatus, loading, modelsLoading, saving, error, modelError, connectionError, load, chooseProvider, selectJob, submit, retryJob, stop }
}
