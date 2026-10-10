import { ref } from 'vue'
import { request } from '../services/api.js'
import { createFaceDetector } from '../features/interviews/face.js'

export function useInterviewIdentity(options = {}) {
  const api = options.api || request
  const detector = options.detector || createFaceDetector()
  const schedule = options.schedule || setTimeout
  const cancel = options.cancel || clearTimeout
  const identity = ref(null)
  const busy = ref(false)
  const error = ref('')
  let id, role, timer, version = 0, stopped = false
  let checking = false
  async function refresh() {
    if (!id || stopped) return
    const current = version
    try {
      const value = await api('/interview-sessions/' + id + '/identity')
      if (current === version && !stopped) identity.value = value
    } catch (exception) {
      if (current === version && !stopped) { identity.value = null; error.value = exception.message }
    } finally { if (current === version && !stopped) { if (timer) cancel(timer); timer = schedule(refresh, 3000) } }
  }
  function load(session) {
    version++
    if (timer) cancel(timer)
    id = session.id; role = session.role
    identity.value = null
    busy.value = false
    error.value = ''
    refresh()
  }
  async function observe(video, enrollment = false) {
    if (stopped || checking || busy.value || role !== 'candidate') return
    const current = version
    checking = true
    busy.value = true
    error.value = ''
    try {
      let value
      try { value = await detector.detect(video) }
      catch { value = { reason: 'model_unavailable' } }
      if (stopped || current !== version) return
      if (enrollment && !value.descriptor) throw new Error('Reference not saved: use a working camera with one clear face in the frame.')
      const endpoint = enrollment ? '/reference' : value.descriptor ? '/check' : '/unknown'
      const body = enrollment ? { ...value, consent: true } : value
      const result = await api('/interview-sessions/' + id + '/identity' + endpoint, { method: 'POST', body: JSON.stringify(body) })
      if (current === version && !stopped) identity.value = result
    } catch (exception) { if (current === version && !stopped) { identity.value = null; error.value = exception.message } }
    finally { checking = false; if (current === version) busy.value = false }
  }
  async function withdraw() {
    if (busy.value || stopped) return
    busy.value = true
    version++
    if (timer) cancel(timer)
    identity.value = null
    try { await api('/interview-sessions/' + id + '/identity/reference', { method: 'DELETE' }); await refresh() }
    catch (exception) { error.value = exception.message }
    finally { busy.value = false; detector.dispose() }
  }
  function stop() { stopped = true; version++; if (timer) cancel(timer); detector.dispose() }
  return { identity, busy, error, load, refresh, observe, withdraw, stop }
}
