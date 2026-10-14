import { ref } from 'vue'
import { request } from '../services/api.js'

export function useCandidateComparison(api = request) {
  const result = ref(null)
  const busy = ref(false)
  const error = ref('')
  let version = 0
  function clear() { version++; result.value = null; busy.value = false; error.value = '' }
  async function compare(jobId, ids) {
    clear()
    if (!jobId || ids.length < 2 || ids.length > 4 || new Set(ids).size !== ids.length) return
    const current = version
    busy.value = true
    try {
      const query = new URLSearchParams(ids.map(id => ['interview_ids', id]))
      const data = await api(`/assessments/jobs/${jobId}/compare?${query}`)
      if (current === version) result.value = data
    } catch (exception) {
      if (current === version) error.value = exception.message
    } finally {
      if (current === version) busy.value = false
    }
  }
  return { result, busy, error, clear, compare }
}
