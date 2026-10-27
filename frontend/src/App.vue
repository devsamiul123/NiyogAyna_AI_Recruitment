<script setup>
import { computed, ref, watch } from 'vue'
import AISelector from './shared/components/AISelector.vue'
import { useAISelection } from './shared/ai/useAISelection.js'
import { useRouter } from 'vue-router'
import { useAuth } from './shared/auth/useAuth'
const router = useRouter()
const interviewRoom = computed(() => !!router.currentRoute.value.params.sessionId)
const { user, home, logout } = useAuth()
const ai = useAISelection()
watch(() => user.value?.role === 'interviewer' ? user.value.id : null, id => {
  if (id) ai.initialize(id)
  else ai.reset()
}, { immediate: true })
const signingOut = ref(false)
const error = ref('')
const links = computed(() => user.value?.role === 'interviewer' ? [
  { to: '/', label: 'Overview' },
  { to: '/jobs', label: 'Jobs' },
  { to: '/cv-workspace', label: 'CV Extract' },
  { to: '/interviews', label: 'Interviews Schedule' },
  { to: '/analysis-reports', label: 'Analysis & Reports' },
  { to: '/candidates', label: 'Candidates' },
  { to: '/profile', label: 'My profile' },
] : user.value?.role === 'admin' ? [{ to: '/admin', label: 'Accounts' }, { to: '/admin/processing-limits', label: 'Processing limits' }, { to: '/admin/office-calendar', label: 'Office calendar' }, { to: '/admin/public-access', label: 'Public access' }, { to: '/admin/documents', label: 'Company documents' }, { to: '/admin/workflow-diagrams', label: 'Workflow diagrams' }] : [{ to: '/candidate/jobs', label: 'Open jobs' }, { to: '/candidate/applications', label: 'My applications' }, { to: '/candidate/interviews', label: 'Interviews' }, { to: '/candidate', label: 'My account' }])
async function signOut() {
  if (signingOut.value) return
  signingOut.value = true
  error.value = ''
  try {
    await logout()
    await router.replace('/login')
  } catch (exception) {
    error.value = exception.message || 'Could not sign out. Try again.'
  } finally {
    signingOut.value = false
  }
}
</script>

<template>
  <div class="layout" :class="{ 'guest-layout': !user, 'room-layout': interviewRoom }">
    <aside v-if="user && !interviewRoom" class="sidebar">
      <RouterLink :to="home" class="brand"><span class="brand-mark">N</span><span>NiyogAyna</span></RouterLink>
      <p class="tagline">Recruitment workspace</p>
      <nav aria-label="Main navigation">
        <RouterLink v-for="link in links" :key="link.to" :to="link.to" class="nav-link" :class="{ active: ['/cv-workspace', '/scoring', '/analysis-reports'].includes(link.to) && router.currentRoute.value.path.startsWith(link.to + '/') }" exact-active-class="active">{{ link.label }}</RouterLink>
        <AISelector v-if="user.role === 'interviewer'" />
      </nav>
      <div class="sidebar-footer">
        <div class="account-menu"><p>{{ user.full_name }}</p><span class="pill">{{ user.role }}</span><button type="button" :disabled="signingOut" @click="signOut">{{ signingOut ? 'Signing out…' : 'Sign out' }}</button><p v-if="error" class="notice error" role="alert">{{ error }}</p></div>
      </div>
    </aside>
    <main><RouterView :key="user?.id || 'guest'" /></main>
  </div>
</template>
