import { ref } from 'vue'
import { listRecords } from '../../shared/services/api'

export function useOverviewData() {
  const jobs = ref([])
  const candidates = ref([])
  const interviews = ref([])
  const loading = ref(true)
  const error = ref('')

  async function load() {
    loading.value = true
    error.value = ''
    try {
      const records = await Promise.all(['jobs', 'candidates', 'interviews/sessions'].map(listRecords))
      ;[jobs.value, candidates.value, interviews.value] = records
    } catch (exception) {
      error.value = exception.message || 'Could not connect to the API'
    } finally {
      loading.value = false
    }
  }

  return { jobs, candidates, interviews, loading, error, load }
}
