import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useCandidateComparison(api = request) {
  const result = ref(null)
  const busy = ref(false)
  const error = ref('')
  let version = 0
  function clear() { version++; result.value = null; busy.value = false; error.value = '' }
  async function compare(jobId, ids) {
    clear()
    if (!jobId || ids.length < 2 || new Set(ids).size !== ids.length) return
    const current = version
    busy.value = true
    try {
      const data = await api(`/analysis-reports/assessments/jobs/${jobId}/compare`, { method: 'POST', body: JSON.stringify({ interview_ids: [...ids] }), timeoutMs: 60000 })
      if (current === version) result.value = data
    } catch (exception) {
      if (current === version) error.value = exception.message
    } finally {
      if (current === version) busy.value = false
    }
  }
  return { result, busy, error, clear, compare }
}
