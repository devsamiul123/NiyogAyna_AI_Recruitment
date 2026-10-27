<script setup>
import { onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { openInterview } from './invitationAccess.js'
import InterviewRoomPage from './InterviewRoomPage.vue'
const route = useRoute()
const router = useRouter()
const ready = ref(false), guest = ref(false), error = ref('')
let version = 0
watch(() => route.params.sessionId, async id => {
  const current = ++version
  ready.value = false; error.value = ''
  try {
    const [state] = await Promise.all([openInterview(id), route.hash ? router.replace({ path: route.path, query: route.query, hash: '' }) : Promise.resolve()])
    if (current === version) { guest.value = state.guest; ready.value = true }
  } catch (exception) { if (current === version) error.value = exception.message }
}, { immediate: true })
onUnmounted(() => { version++ })
</script>
<template>
  <InterviewRoomPage v-if="ready" :guest-access="guest" />
  <section v-else class="panel interview-entry"><h1>Interview access</h1><p v-if="!error" role="status">Opening your interview...</p><template v-else><p class="notice error" role="alert">{{ error }}</p><RouterLink :to="{ path: '/login', query: { next: '/candidate/interviews/' + route.params.sessionId } }">Sign in to your account</RouterLink></template></section>
</template>
<style scoped>
.interview-entry { max-width: 600px; margin: 40px auto; }
</style>
