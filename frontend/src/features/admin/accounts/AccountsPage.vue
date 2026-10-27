<script setup>
import { computed, onMounted, ref } from 'vue'
import AccountForm from '../../../shared/components/AccountForm.vue'
import RequestState from '../../../shared/components/RequestState.vue'
import { useAuth } from '../../../shared/auth/useAuth'
import { listRecords, request } from '../../../shared/services/api'

const { user } = useAuth()
const users = ref([])
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const success = ref('')
const deleting = ref(null)
const filter = ref('all')
const visibleUsers = computed(() => users.value.filter((account) => filter.value === 'all' || account.role === filter.value))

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
  const account = await request('/admin/users', { method: 'POST', body: JSON.stringify(payload) })
  success.value = `${account.role === 'admin' ? 'Admin' : 'Interviewer'} account created for ${account.email}.`
  await load()
}

async function deleteUser() {
  if (busy.value || !deleting.value) return
  busy.value = true
  error.value = ''
  success.value = ''
  try {
    await request(`/admin/users/${deleting.value.id}`, { method: 'DELETE' })
    deleting.value = null
    success.value = 'Account and linked data deleted.'
    await load()
  } catch (exception) {
    error.value = exception.message || 'Could not delete the account'
  } finally {
    busy.value = false
  }
}

onMounted(load)
</script>

<template>
  <header class="page-header"><p class="eyebrow">ADMIN</p><h1>Manage accounts</h1><p class="muted">Manage candidates, interviewers, and administrators.</p></header>
  <p v-if="success" class="notice" role="status">{{ success }}</p>
  <RequestState :loading="loading" :error="error" @retry="load" />
  <section v-if="deleting" class="notice" role="alert">
    <p>Delete the account for <strong>{{ deleting.full_name }}</strong> ({{ deleting.email }}) and all its linked data? Owned jobs, candidate records, interviews, AI requests, and sessions will be removed. This cannot be undone.</p>
    <div class="actions"><button type="button" class="danger" :disabled="busy" @click="deleteUser">{{ busy ? 'Deleting…' : 'Confirm deletion' }}</button><button type="button" class="secondary" :disabled="busy" @click="deleting = null">Cancel</button></div>
  </section>
  <div class="admin-account-stack">
    <section class="panel"><h2>Create a staff account</h2><AccountForm :roles="['interviewer', 'admin']" :submit-account="createAccount" /></section>
    <section class="panel">
      <h2>All accounts <span class="count">{{ users.length }}</span></h2>
      <div class="account-filter"><label for="account-filter">Role</label><select id="account-filter" v-model="filter"><option value="all">All roles</option><option value="candidate">Candidates</option><option value="interviewer">Interviewers</option><option value="admin">Admins</option></select></div>
      <template v-if="!loading"><p v-if="!visibleUsers.length" class="empty">No accounts for this role.</p>
        <article v-for="account in visibleUsers" :key="account.id" class="admin-account-row">
          <strong>{{ account.full_name }}</strong><p>{{ account.email }}</p><span class="pill">{{ account.role }}</span>
          <div class="actions"><button type="button" class="danger" :disabled="busy || account.id === user?.id" @click="deleting = account">{{ account.id === user?.id ? 'Current admin account' : 'Delete user' }}</button></div>
        </article>
      </template>
    </section>
  </div>
</template>

<style scoped>
.admin-account-stack { display: grid; gap: 16px; }.admin-account-stack .panel { margin: 0; }.admin-account-row { display: grid; grid-template-columns: minmax(120px, 1fr) minmax(160px, 2fr) 100px 170px; gap: 12px; align-items: center; padding: 10px 0; border-bottom: 1px solid #e2e8f0; }.admin-account-row p { margin: 0; overflow-wrap: anywhere; }.admin-account-row .actions { margin: 0; justify-content: flex-end; }.admin-account-row button { padding: 6px 10px; }@media (max-width: 720px) { .admin-account-row { grid-template-columns: 1fr 1fr; } }
</style>
