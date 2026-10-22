<script setup>
import { ref } from 'vue'
import { useAISelection } from '../composables/useAISelection.js'

const expanded = ref(false)
const { provider, model, providers, models, loading, error, selectedProvider, ready, chooseProvider, chooseModel, refresh } = useAISelection()
</script>

<template>
  <section class="ai-selector" aria-label="Global text AI settings">
    <button type="button" class="ai-selector-toggle" :aria-expanded="expanded" aria-controls="global-ai-settings" @click="expanded = !expanded">
      <span>AI Provider</span>
      <span v-if="error && !loading" class="ai-selector-status" title="Expand to review AI settings" aria-label="AI settings need attention"></span>
      <svg viewBox="0 0 16 16" width="16" height="16" fill="none" aria-hidden="true" :class="{ expanded }"><path d="m6 4 4 4-4 4" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" /></svg>
    </button>
    <div v-if="expanded" id="global-ai-settings" class="ai-selector-controls" :aria-busy="loading">
      <label for="global-ai-provider">Provider</label>
      <select id="global-ai-provider" :value="provider" :disabled="loading" @change="chooseProvider($event.target.value)">
        <option v-if="!providers.length" :value="provider">{{ provider === 'gemini' ? 'Gemini' : provider }}</option>
        <option v-for="item in providers" :key="item.id" :value="item.id" :disabled="!item.configured">{{ item.label || item.id }}{{ item.configured ? '' : ' · not configured' }}</option>
      </select>
      <div class="ai-selector-model-heading">
        <label for="global-ai-model">Model</label>
        <button type="button" :disabled="loading" aria-label="Refresh AI models" @click="refresh">{{ loading ? 'Loading…' : 'Refresh' }}</button>
      </div>
      <select id="global-ai-model" :value="model" :title="model" :disabled="loading || !models.length" @change="chooseModel($event.target.value)">
        <option v-if="!models.some(item => item.id === model)" :value="model" disabled>{{ model || 'Choose a model' }}</option>
        <option v-for="item in models" :key="item.id" :value="item.id">{{ item.label || item.name || item.id }}</option>
      </select>
      <p v-if="error" class="ai-selector-error" role="alert">{{ error }}</p>
      <p v-else-if="ready">{{ selectedProvider?.local ? 'Local model · new requests' : 'Cloud model · receives submitted content' }}</p>
    </div>
  </section>
</template>

<style scoped>
.ai-selector { min-width: 0; }
.ai-selector-toggle { display: flex; align-items: center; gap: 8px; width: 100%; padding: 9px 11px; border: 0; border-radius: 8px; background: transparent; color: #526176; font: inherit; font-weight: 550; text-align: left; }
.ai-selector-toggle:hover, .ai-selector-toggle[aria-expanded="true"] { background: #f4f6f9; }
.ai-selector-toggle svg { flex-shrink: 0; margin-left: auto; }
.ai-selector-toggle svg.expanded { transform: rotate(90deg); }
.ai-selector-status { width: 6px; height: 6px; border-radius: 50%; background: #b45309; }
.ai-selector-controls { display: grid; gap: 5px; min-width: 0; margin: 4px 0 6px; padding: 9px; border: 1px solid #e2e8f0; border-radius: 8px; background: #f8fafc; }
.ai-selector-model-heading { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-top: 3px; }
.ai-selector-model-heading button { min-height: 22px; padding: 2px 0; background: none; border: 0; color: #475569; font-size: 11px; }
.ai-selector label { margin: 0; font-size: 11px; color: #64748b; }
.ai-selector select { width: 100%; min-width: 0; min-height: 32px; margin: 0; padding: 5px 7px; font-size: 12px; height: 32px; text-overflow: ellipsis; }
.ai-selector p { margin: 3px 0 0; font-size: 11px; line-height: 1.4; color: #64748b; overflow-wrap: anywhere; }
.ai-selector .ai-selector-error { color: #b42318; }
@media (max-width: 680px) { .ai-selector { flex-basis: 100%; } }
</style>
