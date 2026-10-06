<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import AccountForm from '../../components/AccountForm.vue'
import RequestState from '../../components/RequestState.vue'
import { useAuth } from '../../composables/useAuth'
import { listRecords, request } from '../../services/api'

const { user } = useAuth()
const users = ref([])
const jobs = ref([])
const candidates = ref([])
const jobAssignments = reactive({})
const candidateAssignments = reactive({})
const loading = ref(true)
const busy = ref(false)
const error = ref('')
const success = ref('')
const deleting = ref(null)
const filter = ref('all')
const visibleUsers = computed(() => users.value.filter((account) => filter.value === 'all' || account.role === filter.value))
const interviewers = computed(() => users.value.filter((account) => account.role === 'interviewer'))
const candidateAccounts = computed(() => users.value.filter((account) => account.role === 'candidate'))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const records = await Promise.all(['users', 'jobs', 'candidates'].map((resource) => listRecords(`admin/${resource}`)))
    ;[users.value, jobs.value, candidates.value] = records
    for (const job of jobs.value) jobAssignments[job.id] = job.owner_id || ''
    for (const candidate of candidates.value) candidateAssignments[candidate.id] = candidate.user_id || ''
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

async function assign(resource, id, field, value) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  success.value = ''
  try {
    const suffix = resource === 'jobs' ? 'owner' : 'account'
    await request(`/admin/${resource}/${id}/${suffix}`, { method: 'PATCH', body: JSON.stringify({ [field]: value || null }) })
    success.value = 'Account link saved.'
    await load()
  } catch (exception) {
    error.value = exception.message || 'Could not save the account link'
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
  <div class="workspace-grid">
    <section class="panel"><h2>Create a staff account</h2><AccountForm :roles="['interviewer', 'admin']" :submit-account="createAccount" /></section>
    <section class="panel">
      <h2>All accounts <span class="count">{{ users.length }}</span></h2>
      <div class="account-filter"><label for="account-filter">Role</label><select id="account-filter" v-model="filter"><option value="all">All roles</option><option value="candidate">Candidates</option><option value="interviewer">Interviewers</option><option value="admin">Admins</option></select></div>
      <template v-if="!loading"><p v-if="!visibleUsers.length" class="empty">No accounts for this role.</p>
        <article v-for="account in visibleUsers" :key="account.id" class="record">
          <h3>{{ account.full_name }}</h3><p>{{ account.email }}</p><span class="pill">{{ account.role }}</span>
          <div class="actions"><button type="button" class="danger" :disabled="busy || account.id === user?.id" @click="deleting = account">{{ account.id === user?.id ? 'Current admin account' : 'Delete user' }}</button></div>
        </article>
      </template>
    </section>
  </div>
  <section class="panel admin-links">
    <h2>Link records to accounts</h2><p class="muted">Assign records to the correct accounts to control job editing and deletion of related data.</p>
    <div class="workspace-grid">
      <section><h2>Job owners</h2><p v-if="!jobs.length" class="empty">No jobs yet.</p>
        <article v-for="job in jobs" :key="job.id" class="record">
          <h3>{{ job.title }}</h3><label :for="`job-owner-${job.id}`">Interviewer</label><select :id="`job-owner-${job.id}`" v-model="jobAssignments[job.id]" :disabled="busy"><option value="">Unassigned</option><option v-for="account in interviewers" :key="account.id" :value="account.id">{{ account.full_name }} · {{ account.email }}</option></select>
          <div class="actions"><button type="button" :disabled="busy" @click="assign('jobs', job.id, 'owner_id', jobAssignments[job.id])">Save owner</button></div>
        </article>
      </section>
      <section><h2>Candidate account links</h2><p v-if="!candidates.length" class="empty">No candidate records yet.</p>
        <article v-for="candidate in candidates" :key="candidate.id" class="record">
          <h3>{{ candidate.full_name }}</h3><p>{{ candidate.email }}</p><label :for="`candidate-account-${candidate.id}`">Candidate account</label><select :id="`candidate-account-${candidate.id}`" v-model="candidateAssignments[candidate.id]" :disabled="busy"><option value="">Unassigned</option><option v-for="account in candidateAccounts" :key="account.id" :value="account.id">{{ account.full_name }} · {{ account.email }}</option></select>
          <div class="actions"><button type="button" :disabled="busy" @click="assign('candidates', candidate.id, 'user_id', candidateAssignments[candidate.id])">Save account link</button></div>
        </article>
      </section>
    </div>
  </section>
</template>
