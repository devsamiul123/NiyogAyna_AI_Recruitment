<script setup>
defineProps({ batches: { type: Array, default: () => [] }, runs: { type: Array, default: () => [] }, legacy: { type: Array, default: () => [] }, busy: Boolean })
const emit = defineEmits(['cancel'])
const done = batch => Object.entries(batch.counts || {}).reduce((sum, [key, value]) => sum + (['queued', 'running'].includes(key) ? 0 : value), 0)
</script>
<template>
  <section class="panel processing-queue">
    <div class="compact-heading"><h2>Processing queue</h2><span class="count">{{ batches.length }}</span></div>
    <p v-if="!batches.length" class="muted">No active batches.</p>
    <article v-for="batch in batches" :key="batch.operation + batch.id">
      <div class="compact-heading"><strong>{{ batch.operation }}</strong><small>{{ batch.status }}</small></div>
      <progress :value="batch.progress || 0" max="100" :aria-label="batch.operation + ' progress'"></progress>
      <div class="compact-heading"><small>{{ done(batch) }}/{{ batch.total }} finished</small><button class="text-button" :disabled="busy" @click="emit('cancel', batch)">Cancel batch</button></div>
      <details><summary>Files</summary><p v-for="item in batch.items || []" :key="item.id"><strong>{{ item.filename }}</strong> · {{ item.status }}<small v-if="item.error_message">{{ item.error_message }}</small></p></details>
    </article>
    <details class="queue-history"><summary>Processing history</summary><p v-if="!runs.length && !legacy.length" class="muted">No previous runs.</p>
      <article v-for="run in runs" :key="run.id"><strong>{{ run.total }} CVs · {{ run.status.replaceAll('_', ' ') }}</strong><small>{{ new Date(run.created_at).toLocaleString() }} · {{ run.steps?.scoring?.passed || 0 }} scored</small><details v-if="run.error_message"><summary>Issue</summary><p>{{ run.error_message }}</p></details></article>
      <details v-if="legacy.length"><summary>Stage batches</summary><p v-for="batch in legacy" :key="batch.id">{{ batch.operation }} · {{ batch.status }} · {{ batch.total }} CVs</p></details>
    </details>
  </section>
</template>
<style scoped>
.processing-queue { align-self: start; min-width: 0; }.processing-queue article { padding: 12px 0; border-bottom: 1px solid #e2e8f0; }.processing-queue progress { width: 100%; height: 5px; }.processing-queue small { display: block; color: #64748b; }.processing-queue details { margin-top: 10px; font-size: 12px; }.queue-history { border-top: 1px solid #e2e8f0; padding-top: 14px; margin-top: 16px; }
</style>
