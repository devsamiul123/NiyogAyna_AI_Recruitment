import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useScreening(mode = 'search', api = request, schedule = setTimeout, cancel = clearTimeout) {
  const data = ref(null)
  const ranks = ref({
    candidates: [],
    total: 0,
    scored_total: 0,
    email_available: 0,
    cohort: null,
  })
  const batches = ref([])
  const shortlist = ref({ candidates: [], total: 0 })
  const matchDetail = ref(null)
  let shortlistOffset = 0
  let matchVersion = 0
  const loading = ref(false)
  const busy = ref(false)
  const error = ref('')
  const connectionError = ref('')
  const notice = ref('')
  const detail = ref(null)
  const detailLoading = ref(false)
  let id = ''
  let stopped = false
  let epoch = 0
  let read = 0
  let detailVersion = 0
  let timer
  let filters = { offset: 0, label: '', filename: '' }
  let rankFilters = { offset: 0, query: '', cohort: '', email_only: false }

  function poll() {
    if (timer) cancel(timer)
    if (!stopped && id) {
      const active = data.value?.active_search || batches.value.some((batch) => ['queued', 'running'].includes(batch.status))
      timer = schedule(() => refresh(), active ? 2000 : 10000)
    }
  }
  async function refresh() {
    if (!id || stopped) return
    const current = epoch
    const version = ++read
    const searchQuery = new URLSearchParams({
      limit: '25',
      offset: String(filters.offset),
    })
    if (filters.label) searchQuery.set('label', filters.label)
    if (filters.filename) searchQuery.set('filename', filters.filename)
    const rankingQuery = new URLSearchParams({
      limit: '50',
      offset: String(rankFilters.offset),
      query: rankFilters.query,
      email_only: String(rankFilters.email_only),
    })
    if (rankFilters.cohort) rankingQuery.set('cohort', rankFilters.cohort)
    try {
      const results = await Promise.all(
        mode === 'scoring'
          ? [
              api('/cv-workspace/screening/jobs/' + id + '?' + searchQuery),
              api('/cv-workspace/screening/jobs/' + id + '/ranking?' + rankingQuery),
              api('/cv-workspace/screening/jobs/' + id + '/batches'),
              api('/cv-workspace/screening/jobs/' + id + '/shortlist?limit=25&offset=' + shortlistOffset),
            ]
          : [api('/cv-workspace/screening/jobs/' + id + '?' + searchQuery)],
      )
      if (stopped || current !== epoch || version !== read) return
      data.value = results[0]
      if (mode === 'scoring') {
        ranks.value = results[1]
        batches.value = results[2]
        shortlist.value = results[3]
      }
      connectionError.value = ''
    } catch (exception) {
      if (!stopped && current === epoch && version === read) connectionError.value = exception.message
    } finally {
      if (!stopped && current === epoch && version === read) {
        loading.value = false
        poll()
      }
    }
  }
  async function load(jobId) {
    epoch++
    detailVersion++
    id = jobId || ''
    if (timer) cancel(timer)
    data.value = detail.value = null
    ranks.value = {
      candidates: [],
      total: 0,
      scored_total: 0,
      email_available: 0,
      cohort: null,
    }
    batches.value = []
    shortlist.value = { candidates: [], total: 0 }
    shortlistOffset = 0
    matchDetail.value = null
    matchVersion++
    filters = { offset: 0, label: '', filename: '' }
    rankFilters = { offset: 0, query: '', cohort: '', email_only: false }
    error.value = notice.value = connectionError.value = ''
    loading.value = Boolean(id)
    if (id) await refresh()
  }
  async function act(path, body, message) {
    if (busy.value || !id) return null
    busy.value = true
    error.value = notice.value = ''
    const current = epoch
    try {
      const value = await api('/cv-workspace/screening/jobs/' + id + path, {
        method: 'POST',
        ...(body ? { body: JSON.stringify(body) } : {}),
        timeoutMs: 30000,
      })
      if (stopped || current !== epoch) return null
      notice.value = message
      await refresh()
      return value
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
      return null
    } finally {
      if (!stopped) busy.value = false
    }
  }
  async function search(settings) {
    return act(
      '/search',
      settings,
      'Semantic matching queued using this job description. It continues when you leave or sign out.',
    )
  }
  async function score(settings) {
    return act('/score', settings, 'Selected candidates queued for scoring. Unmatched CVs are excluded.')
  }
  async function filterShortlist(offset) {
    shortlistOffset = offset
    await refresh()
  }
  async function showMatch(cvId) {
    const current = epoch
    const version = ++matchVersion
    matchDetail.value = null
    try {
      const value = await api('/cv-workspace/screening/jobs/' + id + '/files/' + cvId + '/match')
      if (!stopped && current === epoch && version === matchVersion) matchDetail.value = value
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
    }
  }
  async function cancelMatch(searchId, itemId) {
    return act('/search/' + searchId + '/items/' + itemId + '/cancel', null, 'Semantic matching cancelled for this CV.')
  }
  async function cancelSearch(searchId) {
    return act('/search/' + searchId + '/cancel', null, 'Semantic search cancelled. Saved CV text is preserved.')
  }
  async function cancelBatch(batchId) {
    return act('/batches/' + batchId + '/cancel', null, 'Scoring batch cancelled. Completed scores are preserved.')
  }
  async function filter(values) {
    filters = { ...filters, ...values }
    await refresh()
  }
  async function filterRanks(values) {
    rankFilters = { ...rankFilters, ...values }
    await refresh()
  }
  async function openDetail(itemId) {
    const current = epoch
    const version = ++detailVersion
    detailLoading.value = true
    detail.value = null
    try {
      const value = await api('/cv-workspace/screening/jobs/' + id + '/results/' + itemId)
      if (!stopped && current === epoch && version === detailVersion) detail.value = value
    } catch (exception) {
      if (!stopped && current === epoch && version === detailVersion) error.value = exception.message
    } finally {
      if (!stopped && current === epoch && version === detailVersion) detailLoading.value = false
    }
  }
  function updateContact(cvId, value) {
    if (stopped) return
    read++
    loading.value = false
    poll()
    if (detail.value?.cv_id === cvId) detail.value.contact = value
    const candidates = ranks.value.candidates
    const previous = candidates.find((candidate) => candidate.cv_id === cvId)?.contact.email
    ranks.value = {
      ...ranks.value,
      candidates: candidates.map((candidate) => candidate.cv_id === cvId ? { ...candidate, contact: value } : candidate),
      email_available: ranks.value.email_available + (candidates.some((candidate) => candidate.cv_id === cvId)
        ? Number(Boolean(value.email)) - Number(Boolean(previous)) : 0),
    }
  }
  async function saveContact(cvId, values) {
    const current = epoch
    try {
      const value = await api('/cv-workspace/screening/jobs/' + id + '/files/' + cvId + '/contact', {
        method: 'PATCH',
        body: JSON.stringify(values),
      })
      if (!stopped && current === epoch) {
        updateContact(cvId, value)
        await refresh()
      }
      return true
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
      return false
    }
  }
  function closeDetail() {
    detailVersion++
    detail.value = null
    detailLoading.value = false
  }
  function stop() {
    stopped = true
    epoch++
    read++
    detailVersion++
    if (timer) cancel(timer)
  }
  return {
    data,
    ranks,
    batches,
    shortlist,
    matchDetail,
    showMatch,
    filterShortlist,
    cancelMatch,
    loading,
    busy,
    error,
    connectionError,
    notice,
    detail,
    detailLoading,
    load,
    refresh,
    search,
    score,
    cancelSearch,
    cancelBatch,
    filter,
    filterRanks,
    openDetail,
    closeDetail,
    saveContact,
    updateContact,
    stop,
  }
}
