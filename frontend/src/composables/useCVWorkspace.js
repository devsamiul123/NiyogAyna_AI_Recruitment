import { ref } from 'vue'
import { request } from '../services/api.js'

export function useCVWorkspace(api = request, schedule = setTimeout, cancel = clearTimeout) {
  const jobs = ref([])
  const workspace = ref(null)
  const history = ref({ batches: [], total: 0 })
  const providers = ref([])
  const models = ref([])
  const worker = ref(null)
  const loading = ref(true)
  const busy = ref(false)
  const modelsLoading = ref(false)
  const error = ref('')
  const connectionError = ref('')
  const modelError = ref('')
  const notice = ref('')
  const uploadResults = ref(null)
  const detail = ref(null)
  const detailLoading = ref(false)
  let stopped = false
  let timer = null
  let epoch = 0
  let reads = 0
  let modelEpoch = 0
  let detailEpoch = 0
  let selectedId = ''
  let filters = { offset: 0, search: '', status: '' }
  let historyOffset = 0

  async function loadJobs() {
    const records = []
    for (let offset = 0; ; offset += 100) {
      const page = await api('/cvs/jobs?limit=100&offset=' + offset)
      if (stopped) return
      records.push(...page)
      if (page.length < 100) break
    }
    jobs.value = records
  }

  function planPoll() {
    if (timer !== null) cancel(timer)
    if (!stopped && selectedId) timer = schedule(() => refresh(), 2500)
  }

  async function refresh(initial = false) {
    const current = epoch
    const read = ++reads
    const id = selectedId
    if (!id) return
    if (initial) loading.value = true
    const query = new URLSearchParams({ limit: '25', offset: String(filters.offset) })
    if (filters.status) query.set('status', filters.status)
    if (filters.search) query.set('search', filters.search)
    try {
      const [value, batches, availability] = await Promise.all([
        api('/cvs/jobs/' + id + '?' + query),
        api('/cvs/jobs/' + id + '/batches?offset=' + historyOffset),
        api('/ai/worker-status'),
      ])
      if (stopped || current !== epoch || read !== reads) return
      workspace.value = value
      history.value = batches
      worker.value = availability
      jobs.value = jobs.value.map((job) => (job.id === id ? { ...job, stats: value.stats } : job))
      connectionError.value = ''
      if (detail.value) await showDetail(detail.value.id, true)
    } catch (exception) {
      if (!stopped && current === epoch && read === reads) connectionError.value = exception.message
    } finally {
      if (!stopped && current === epoch && read === reads) {
        loading.value = false
        planPoll()
      }
    }
  }

  async function selectJob(id) {
    epoch++
    reads++
    detailEpoch++
    if (timer !== null) cancel(timer)
    selectedId = id || ''
    filters = { offset: 0, search: '', status: '' }
    historyOffset = 0
    workspace.value = null
    history.value = { batches: [], total: 0 }
    detail.value = null
    uploadResults.value = null
    error.value = notice.value = connectionError.value = ''
    detailLoading.value = false
    loading.value = Boolean(id)
    if (id) await refresh(true)
    else await loadJobs()
  }

  async function load() {
    loading.value = true
    try {
      const catalog = await api('/ai/providers')
      if (stopped) return
      providers.value = catalog
      await loadJobs()
    } catch (exception) {
      if (!stopped) error.value = exception.message
    } finally {
      if (!stopped) loading.value = false
    }
  }

  async function chooseProvider(provider, refreshModels = false) {
    const current = ++modelEpoch
    modelsLoading.value = true
    models.value = []
    modelError.value = ''
    try {
      const result = await api('/ai/models?provider=' + encodeURIComponent(provider) + '&refresh=' + refreshModels)
      if (!stopped && current === modelEpoch) models.value = result
    } catch (exception) {
      if (!stopped && current === modelEpoch) modelError.value = exception.message
    } finally {
      if (!stopped && current === modelEpoch) modelsLoading.value = false
    }
  }

  async function act(action, message = '') {
    if (busy.value || !selectedId) return false
    const id = selectedId
    const current = epoch
    busy.value = true
    error.value = notice.value = ''
    try {
      const value = await action(id)
      if (stopped || current !== epoch) return false
      if (value.results) {
        uploadResults.value = value
        notice.value = value.stored + ' CVs stored. They will wait until you click Extract text.'
      } else if (message) notice.value = message
      else notice.value = 'Batch ' + value.sequence + ' queued with ' + value.total + ' CVs. You can leave this page or sign out.'
      await refresh()
      return true
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
      return false
    } finally {
      if (!stopped) busy.value = false
    }
  }

  async function upload(files) {
    const data = new FormData()
    for (const file of files) data.append('files', file)
    return act((id) => api('/cvs/jobs/' + id + '/upload', { method: 'POST', body: data, timeoutMs: 120000 }))
  }

  async function process(operation, settings, cvId = null, retryFailed = false) {
    return act((id) =>
      api('/cvs/jobs/' + id + (operation === 'analysis' ? '/analyze' : '/extract'), {
        method: 'POST',
        body: JSON.stringify({ ...settings, ...(cvId ? { cv_ids: Array.isArray(cvId) ? cvId : [cvId] } : {}), retry_failed: retryFailed }),
      }),
    )
  }

  async function cancelBatch(batchId, itemId = null) {
    return act(
      (id) =>
        api('/cvs/jobs/' + id + '/batches/' + batchId + (itemId ? '/items/' + itemId : '') + '/cancel', {
          method: 'POST',
        }),
      itemId ? 'CV cancelled. The batch continues with the next file.' : 'Batch cancelled. The next queued batch can start.',
    )
  }

  async function filterFiles(values) {
    filters = { ...filters, ...values }
    await refresh()
  }

  async function historyPage(offset) {
    historyOffset = offset
    await refresh()
  }

  async function showDetail(cvId, poll = false) {
    const current = epoch
    const version = ++detailEpoch
    if (!poll) {
      detail.value = null
      detailLoading.value = true
    }
    try {
      const value = await api('/cvs/jobs/' + selectedId + '/files/' + cvId)
      if (!stopped && current === epoch && version === detailEpoch) detail.value = value
    } catch (exception) {
      if (!stopped && current === epoch && version === detailEpoch) error.value = exception.message
    } finally {
      if (!stopped && current === epoch && version === detailEpoch) detailLoading.value = false
    }
  }

  function closeDetail() {
    detailEpoch++
    detail.value = null
    detailLoading.value = false
  }
  function stop() {
    stopped = true
    epoch++
    modelEpoch++
    detailEpoch++
    reads++
    if (timer !== null) cancel(timer)
  }
  return {
    jobs,
    workspace,
    history,
    providers,
    models,
    worker,
    loading,
    busy,
    modelsLoading,
    error,
    connectionError,
    modelError,
    notice,
    uploadResults,
    detail,
    detailLoading,
    load,
    selectJob,
    refresh,
    chooseProvider,
    upload,
    process,
    cancelBatch,
    filterFiles,
    historyPage,
    showDetail,
    closeDetail,
    stop,
  }
}
