import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useInvitations(api = request, schedule = setTimeout, cancel = clearTimeout) {
  const data = ref({ configured: false, invitations: [], total: 0, reserved_cv_ids: [] })
  const error = ref('')
  const notice = ref('')
  const busy = ref(false)
  const loading = ref(false)
  let id = ''
  let epoch = 0
  let read = 0
  let offset = 0
  let stopped = false
  let timer

  async function refresh() {
    if (!id || stopped) return
    const current = epoch
    const version = ++read
    try {
      const result = await api('/interviews/invitations/jobs/' + id + '?offset=' + offset + '&limit=25')
      if (stopped || current !== epoch || version !== read) return
      data.value = result
      error.value = ''
    } catch (exception) {
      if (!stopped && current === epoch && version === read) error.value = exception.message
    } finally {
      if (!stopped && current === epoch && version === read) {
        loading.value = false
        if (timer) cancel(timer)
        timer = schedule(refresh, 5000)
      }
    }
  }
  async function load(jobId) {
    epoch++
    if (timer) cancel(timer)
    id = jobId || ''
    offset = 0
    error.value = notice.value = ''
    data.value = { configured: false, invitations: [], total: 0, reserved_cv_ids: [] }
    loading.value = Boolean(id)
    if (id) await refresh()
  }
  async function act(suffix, body) {
    if (!id || busy.value || stopped) return false
    const current = epoch
    busy.value = true
    error.value = notice.value = ''
    try {
      await api('/interviews/invitations/jobs/' + id + suffix, {
        method: 'POST',
        ...(body ? { body: JSON.stringify(body) } : {}),
        timeoutMs: 30000,
      })
      if (stopped || current !== epoch) return false
      notice.value = suffix.endsWith('/cancel') ? 'Invitation cancelled.' : suffix === '' ? 'Sessions saved and invitations queued. Delivery continues when you leave or sign out.' : 'Invitation queued for retry. Its existing session is preserved.'
      await refresh()
      return true
    } catch (exception) {
      if (!stopped && current === epoch) error.value = exception.message
      return false
    } finally {
      if (!stopped) busy.value = false
    }
  }
  async function page(value) {
    offset = value
    await refresh()
  }
  function stop() {
    stopped = true
    epoch++
    read++
    if (timer) cancel(timer)
  }
  return { data, error, notice, busy, loading, load, refresh, page, stop,
    send: (payload) => act('', payload),
    retry: (invitationId) => act('/' + invitationId + '/retry'),
    renewAccess: (invitationId) => act('/' + invitationId + '/renew-access'),
    cancelInvitation: (invitationId) => act('/' + invitationId + '/cancel'),
  }
}
