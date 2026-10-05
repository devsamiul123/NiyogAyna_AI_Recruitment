<script setup>
import { onMounted, ref } from 'vue'
import AccountForm from '../../components/AccountForm.vue'
import RequestState from '../../components/RequestState.vue'
import { listRecords, request } from '../../services/api'
const users = ref([])
const loading = ref(true)
const error = ref('')
const success = ref('')
async function load() {
  loading.value = true
  error.value = ''
  try {
    users.value = await listRecords('admin/users')
  } catch (exception) {
    error.value = exception.message || 'Could not load accounts'
  } finally {
    loading.value = false
  }
}
async function createAccount(payload) {
  success.value = ''
  const user = await request('/admin/users', { method: 'POST', body: JSON.stringify(payload) })
  success.value = `${user.role === 'admin' ? 'Admin' : 'Interviewer'} account created for ${user.email}.`
  await load()
}
onMounted(load)
</script>
<template>
  <header class="page-header"><p class="eyebrow">ADMIN</p><h1>Manage accounts</h1><p class="muted">Create interviewer accounts and give other administrators access.</p></header>
  <p v-if="success" class="notice" role="status">{{ success }}</p>
  <div class="workspace-grid">
    <section class="panel"><h2>Create a staff account</h2><AccountForm :roles="['interviewer', 'admin']" :submit-account="createAccount" /></section>
    <section class="panel"><h2>Staff accounts <span class="count">{{ users.length }}</span></h2>
      <RequestState :loading="loading" :error="error" @retry="load" />
      <template v-if="!loading && !error"><p v-if="!users.length" class="empty">No staff accounts yet.</p><article v-for="user in users" :key="user.id" class="record"><h3>{{ user.full_name }}</h3><p>{{ user.email }}</p><span class="pill">{{ user.role === 'admin' ? 'Admin' : 'Interviewer' }}</span></article></template>
    </section>
  </div>
</template>
