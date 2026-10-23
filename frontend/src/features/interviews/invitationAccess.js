import { request } from '../../services/api.js'

export async function openInterview(id, api = request, location = globalThis.location, history = globalThis.history) {
  const token = new URLSearchParams(location?.hash.slice(1) || '').get('invite')
  if (token) {
    const path = location.pathname + location.search
    history.replaceState({ ...history.state, current: path }, '', path)
  }
  if (token) await api(`/interview-sessions/${id}/access`, { method: 'POST', body: JSON.stringify({ token }) })
  return api(`/interview-sessions/${id}/access-status`)
}
