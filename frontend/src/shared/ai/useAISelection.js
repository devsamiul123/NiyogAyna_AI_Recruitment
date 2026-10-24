import { computed, readonly, ref } from 'vue'
import { request } from '../services/api.js'

export const DEFAULT_PROVIDER = 'gemini'
export const DEFAULT_MODEL = 'gemini-3.5-flash-lite'

export function createAISelection(api = request, storage = () => globalThis.localStorage) {
  const provider = ref(DEFAULT_PROVIDER)
  const model = ref(DEFAULT_MODEL)
  const providers = ref([])
  const models = ref([])
  const loading = ref(false)
  const error = ref('')
  const selectedProvider = computed(() => providers.value.find(item => item.id === provider.value))
  const ready = computed(() => !loading.value && !error.value && Boolean(selectedProvider.value?.configured)
    && models.value.some(item => item.id === model.value))
  let owner = null
  let version = 0
  let pending = null
  const key = () => 'niyogayna.ai-selection.' + owner

  function persist() {
    if (!owner) return
    try { storage()?.setItem(key(), JSON.stringify({ provider: provider.value, model: model.value })) } catch {}
  }

  function reset() {
    version++
    owner = null
    pending = null
    provider.value = DEFAULT_PROVIDER
    model.value = DEFAULT_MODEL
    providers.value = []
    models.value = []
    loading.value = false
    error.value = ''
  }

  async function loadModels(refresh = false) {
    const current = ++version
    const chosen = provider.value
    models.value = []
    error.value = ''
    loading.value = true
    try {
      if (!selectedProvider.value?.configured) {
        error.value = 'Provider not configured. Choose another or configure its API key.'
        return
      }
      const result = await api('/ai/models?provider=' + encodeURIComponent(chosen) + '&refresh=' + refresh)
      if (current !== version) return
      models.value = result
      if (!result.some(item => item.id === model.value)) {
        if (chosen === DEFAULT_PROVIDER && model.value === DEFAULT_MODEL) {
          error.value = 'Default model unavailable. Choose an available model or refresh.'
        } else {
          model.value = result[0]?.id || ''
          if (!model.value) error.value = 'No available text models. Refresh or choose another provider.'
        }
      }
      persist()
    } catch (exception) {
      if (current === version) error.value = exception.message || 'Could not load text models.'
    } finally {
      if (current === version) loading.value = false
    }
  }

  async function initialize(userId) {
    if (owner === userId) return pending
    reset()
    if (!userId) return
    owner = userId
    try {
      const saved = JSON.parse(storage()?.getItem(key()) || 'null')
      if (typeof saved?.provider === 'string' && typeof saved?.model === 'string') {
        provider.value = saved.provider
        model.value = saved.model
      }
    } catch {}
    const current = ++version
    loading.value = true
    pending = (async () => {
      try {
        const catalog = await api('/ai/providers')
        if (current !== version) return
        providers.value = catalog
        if (!catalog.some(item => item.id === provider.value)) {
          provider.value = DEFAULT_PROVIDER
          model.value = DEFAULT_MODEL
        }
        await loadModels()
      } catch (exception) {
        if (current === version) {
          error.value = exception.message || 'Could not load AI providers.'
          loading.value = false
        }
      }
    })()
    return pending
  }

  async function chooseProvider(value) {
    provider.value = value
    model.value = value === DEFAULT_PROVIDER ? DEFAULT_MODEL : ''
    persist()
    await loadModels()
  }

  function chooseModel(value) {
    if (!models.value.some(item => item.id === value)) return
    model.value = value
    error.value = ''
    persist()
  }

  async function refresh() {
    if (!owner) return
    const current = ++version
    loading.value = true
    error.value = ''
    try {
      const catalog = await api('/ai/providers')
      if (current !== version) return
      providers.value = catalog
      return await loadModels(true)
    } catch (exception) {
      if (current === version) {
        error.value = exception.message || 'Could not refresh AI providers.'
        loading.value = false
      }
    }
  }

  function selection() {
    return { provider: provider.value, model: model.value }
  }

  return {
    provider: readonly(provider), model: readonly(model), providers: readonly(providers), models: readonly(models),
    loading: readonly(loading), error: readonly(error), selectedProvider, ready,
    initialize, reset, chooseProvider, chooseModel, refresh, selection,
  }
}

const shared = createAISelection()
export function useAISelection() {
  return shared
}
