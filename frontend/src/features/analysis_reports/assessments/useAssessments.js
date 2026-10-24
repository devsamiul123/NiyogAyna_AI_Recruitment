import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'

export function useAssessments(api = request) {
  const workspace = ref(null)
  const loading = ref(false)
  const saving = ref(false)
  const error = ref('')
  let version = 0
  let selected = ''

  async function load(id, preserve = false) {
    const current = ++version
    const keep = preserve && id === selected
    selected = id
    if (!keep) workspace.value = null
    error.value = ''
    loading.value = !!id && !keep
    if (!id) return
    try {
      const data = await api(`/analysis-reports/assessments/interviews/${id}`)
      if (current === version) workspace.value = data
    } catch (exception) {
      if (current === version) error.value = exception.message
    } finally {
      if (current === version) loading.value = false
    }
  }

  async function save() {
    if (saving.value || !workspace.value?.source_hash) return
    const current = version
    const id = selected
    saving.value = true
    error.value = ''
    try {
      const saved = await api(`/analysis-reports/assessments/interviews/${id}`, {
        method: 'POST', body: JSON.stringify({ source_hash: workspace.value.source_hash }),
      })
      if (current === version && workspace.value) workspace.value.saved = saved
    } catch (exception) {
      if (current === version) {
        if ([401, 403, 404].includes(exception.status)) workspace.value = null
        error.value = exception.message
      }
    } finally {
      saving.value = false
    }
  }

  return { workspace, loading, saving, error, load, save }
}
