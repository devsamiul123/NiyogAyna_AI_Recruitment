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
    const result = await api('/jobs/' + id + '/detail')
    const timeline = result.generation ? await api('/jobs/' + id + '/events') : []
    if (stopped || version !== selection) return
    selected.value = result
    events.value = timeline
  }

  async function selectJob(id) {
    const version = ++selection
    selected.value = null
    events.value = []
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
    saving.value = true
    error.value = ''
    try {
      await api('/jobs/' + id + '/retry', { method: 'POST' })
      await readDetail(id, selection)
      planPoll()
    } catch (exception) {
      if (!stopped) error.value = exception.message
    } finally {
      if (!stopped) saving.value = false
    }
  }

  function stop() {
    stopped = true
    selection++
    modelRequest++
    pollRequest++
    if (timer !== null) unschedule(timer)
  }

  return { providers, models, documents, jobs, selected, events, workerStatus, loading, detailLoading, modelsLoading, saving, error, modelError, connectionError, chooseProvider, selectJob, load, submit, retryJob, stop }
}
