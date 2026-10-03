import { ref } from 'vue'
import { createRecord, listRecords } from '../services/api'

export function useFoundation() {
  const jobs = ref([])
  const candidates = ref([])
  const interviews = ref([])
  const loading = ref(true)
  const saving = ref(false)
  const error = ref('')

  async function load() {
    loading.value = true
    error.value = ''
    try {
      const records = await Promise.all(['jobs', 'candidates', 'interviews'].map(listRecords))
      ;[jobs.value, candidates.value, interviews.value] = records
    } catch (exception) {
      error.value = exception.message || 'Could not connect to the API'
    } finally {
      loading.value = false
    }
  }

  async function save(resource, payload) {
    if (saving.value) return false
    saving.value = true
    error.value = ''
    try {
      await createRecord(resource, payload)
      await load()
      return true
    } catch (exception) {
      error.value = exception.message || 'Could not save the record'
      return false
    } finally {
      saving.value = false
    }
  }

  function jobTitle(id) {
    return jobs.value.find((job) => job.id === id)?.title || 'Unknown job'
  }

  function candidateName(id) {
    return candidates.value.find((candidate) => candidate.id === id)?.full_name || 'Unknown candidate'
  }

  return { jobs, candidates, interviews, loading, saving, error, load, save, jobTitle, candidateName }
}
