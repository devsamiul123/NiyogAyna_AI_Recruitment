<script setup>
import { useRoute, useRouter } from 'vue-router'
import { candidateReturn } from './access'
import AccountForm from '../../components/AccountForm.vue'
import { request } from '../../services/api'
const router = useRouter()
const route = useRoute()
async function register(payload) {
  await request('/auth/register', { method: 'POST', body: JSON.stringify(payload) })
  await router.replace({ path: '/login', query: { registered: '1', ...(candidateReturn(route.query.next) ? { next: candidateReturn(route.query.next) } : {}) } })
}
</script>
<template>
  <section class="panel login-panel">
    <header class="page-header"><p class="eyebrow">CANDIDATE</p><h1>Create your account</h1><p class="muted">Register to access your candidate account.</p></header>
    <AccountForm :submit-account="register" submit-label="Register" />
    <p class="candidate-note">Already registered? <RouterLink :to="{ path: '/login', query: candidateReturn(route.query.next) ? { next: candidateReturn(route.query.next) } : {} }">Sign in</RouterLink></p>
  </section>
</template>
