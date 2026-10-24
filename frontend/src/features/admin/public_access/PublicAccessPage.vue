<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { request } from '../../../shared/services/api.js'
const state = ref({ status: 'loading', url: '' }), busy = ref(false), error = ref('')
let timer, stopped = false
async function refresh() {
  clearTimeout(timer)
  try { const value = await request('/admin/public-access'); if (!stopped) state.value = value }
  catch (exception) { if (!stopped) error.value = exception.message }
  finally { if (!stopped) timer = setTimeout(refresh, 4000) }
}
async function change(action) {
  if (busy.value) return
  busy.value = true; error.value = ''
  try { await request('/admin/public-access/' + action, { method: 'POST' }); await refresh() }
  catch (exception) { if (!stopped) error.value = exception.message }
  finally { busy.value = false }
}
onMounted(refresh)
onUnmounted(() => { stopped = true; clearTimeout(timer) })
</script>
<template>
  <div><header class="page-header"><h1>Public interview access</h1><p class="muted">Start a temporary public address for this application.</p></header>
    <section class="panel public-access-panel"><div class="compact-heading"><h2>Quick Tunnel</h2><span class="pill">{{ state.status }}</span></div>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-if="state.status === 'disabled'" class="notice">Set QUICK_TUNNEL_ENABLED=true and recreate the backend and worker to enable this control.</p>
      <p v-if="state.url"><a :href="state.url" target="_blank" rel="noopener noreferrer">{{ state.url }}</a></p>
      <p v-else-if="state.status === 'starting'" role="status">Waiting for Cloudflare to connect...</p>
      <div class="actions"><button :disabled="busy || ['loading', 'disabled', 'starting', 'running'].includes(state.status)" @click="change('start')">Start public link</button><button class="secondary" :disabled="busy || !['starting', 'running'].includes(state.status)" @click="change('stop')">Stop tunnel</button></div>
      <p class="muted">Starting exposes the application through Cloudflare. New invitations use this address automatically. Keep the PC, application and tunnel running; restarting the tunnel changes the address and old links stop working.</p>
      <p class="muted">For a stable named tunnel, leave Quick Tunnel disabled and configure APPLICATION_BASE_URL.</p>
    </section>
  </div>
</template>
<style scoped>
.public-access-panel { max-width: 760px; }.public-access-panel p { overflow-wrap: anywhere; }.public-access-panel .actions { margin: 16px 0; }.public-access-panel .muted { font-size: 12px; }
</style>
