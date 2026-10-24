<script setup>
defineProps({ loading: Boolean, error: String })
defineEmits(['retry'])
</script>

<template>
  <div v-if="error" class="notice error" role="alert">
    <span>{{ error }}</span>
    <button type="button" class="secondary" :disabled="loading" @click="$emit('retry')">Retry</button>
  </div>
  <p v-if="loading" role="status" class="muted">Loading records…</p>
</template>
