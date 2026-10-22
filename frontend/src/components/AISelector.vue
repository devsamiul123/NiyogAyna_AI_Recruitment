<script setup>
import { useAISelection } from '../composables/useAISelection.js'

const { provider, model, providers, models, loading, error, selectedProvider, ready, chooseProvider, chooseModel, refresh } = useAISelection()
</script>

<template>
  <section class="ai-selector" aria-label="Global text AI settings" :aria-busy="loading">
    <div class="ai-selector-heading">
      <strong>Text AI</strong>
      <button type="button" :disabled="loading" aria-label="Refresh AI models" @click="refresh">{{ loading ? 'Loading…' : 'Refresh' }}</button>
    </div>
    <label for="global-ai-provider">Provider</label>
    <select id="global-ai-provider" :value="provider" :disabled="loading" @change="chooseProvider($event.target.value)">
      <option v-if="!providers.length" :value="provider">{{ provider === 'gemini' ? 'Gemini' : provider }}</option>
      <option v-for="item in providers" :key="item.id" :value="item.id" :disabled="!item.configured">{{ item.label || item.id }}{{ item.configured ? '' : ' · not configured' }}</option>
    </select>
    <label for="global-ai-model">Model</label>
    <select id="global-ai-model" :value="model" :disabled="loading || !models.length" @change="chooseModel($event.target.value)">
      <option v-if="!models.some(item => item.id === model)" :value="model" disabled>{{ model || 'Choose a model' }}</option>
      <option v-for="item in models" :key="item.id" :value="item.id">{{ item.label || item.name || item.id }}</option>
    </select>
    <p v-if="error" class="ai-selector-error" role="alert">{{ error }}</p>
    <p v-else-if="ready">{{ selectedProvider?.local ? 'Local model · new requests' : 'Cloud model · receives submitted content' }}</p>
  </section>
</template>

<style scoped>
.ai-selector { display: grid; gap: 4px; min-width: 0; padding: 10px; border: 1px solid #dce2eb; border-radius: 10px; background: #f8fafc; }
.ai-selector-heading { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.ai-selector-heading strong { font-size: 12px; }
.ai-selector-heading button { padding: 2px 0; background: none; border: 0; color: #475569; font-size: 11px; }
.ai-selector label { margin: 0; font-size: 11px; color: #64748b; }
.ai-selector select { width: 100%; min-width: 0; margin: 0; padding: 5px 7px; font-size: 12px; height: 31px; }
.ai-selector p { margin: 3px 0 0; font-size: 11px; line-height: 1.4; color: #64748b; }
.ai-selector .ai-selector-error { color: #b42318; }
</style>
