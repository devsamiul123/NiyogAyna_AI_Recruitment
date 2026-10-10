<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useInterviewIdentity } from '../../composables/useInterviewIdentity.js'
const props = defineProps({ session: { type: Object, required: true }, video: Object, cameraOff: Boolean })
const flow = useInterviewIdentity()
const { identity, busy, error } = flow
const consent = ref(false)
const reason = computed(() => ({
  not_checked: 'Not checked or the last check expired.', reference_match: 'The face matches the enrolled reference.',
  low_similarity: 'Low similarity: confirm the candidate manually.', no_face: 'No clear face is visible.',
  multiple_faces: 'More than one face is visible.', camera_off: 'The camera is off.',
  model_unavailable: 'The local face model is unavailable.', reference_unavailable: 'The saved reference cannot be read.'
}[identity.value?.reason] || 'Identity is unknown.'))
watch(() => props.session.id, () => { consent.value = false; flow.load(props.session) }, { immediate: true })
async function removeReference() { await flow.withdraw(); consent.value = false }
const interval = setInterval(() => {
  if (props.session.role === 'candidate' && props.session.status !== 'completed' && props.session.candidate_joined_at && identity.value?.enrolled && !busy.value) flow.observe(props.cameraOff ? null : props.video)
}, 5000)
onUnmounted(() => { clearInterval(interval); flow.stop() })
</script>

<template>
  <section class="identity-panel">
    <h2>Candidate identity and profile (optional)</h2>
    <p role="status"><strong>{{ identity?.state === 'matched' ? 'Reference matched' : 'Unknown' }}</strong> · {{ reason }}</p>
    <p v-if="identity?.similarity != null">Face similarity: {{ identity.similarity.toFixed(3) }} · match threshold {{ identity.threshold }}. This is a similarity score, not a probability of identity.</p>
    <p class="muted">Matching compares the camera face with a self-enrolled candidate reference. It does not prove legal identity or detect spoofing. The call can continue without it.</p>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <template v-if="session.role === 'candidate'">
      <p>Camera images stay in this browser. With your consent, a face descriptor is encrypted on this server for up to 30 days. Matching runs every five seconds while enrolled in an open room. Withdrawal deletes the reference and clears its matches; it does not delete your CV or transcript.</p>
      <p v-if="identity?.enrolled">Reference expires: {{ new Date(identity.reference_expires_at).toLocaleString() }}</p>
      <label v-if="session.status !== 'completed'"><input v-model="consent" type="checkbox" :disabled="busy" /> I consent to storing my face descriptor and checking it during interviews.</label>
      <div class="actions">
        <button v-if="session.status !== 'completed'" :disabled="busy || !consent || !video || cameraOff" @click="flow.observe(video, true)">{{ busy ? 'Checking face…' : identity?.enrolled ? 'Replace reference with my current face' : 'Enroll my current face' }}</button>
        <button v-if="identity?.enrolled && session.status !== 'completed'" class="secondary" :disabled="busy" @click="flow.observe(cameraOff ? null : video)">Check now</button>
        <button v-if="identity?.enrolled" class="secondary" :disabled="busy" @click="removeReference">Withdraw consent and delete reference</button>
      </div>
    </template>
    <div v-if="session.role === 'interviewer' && identity?.profile" class="matched-profile">
      <h3>{{ identity.profile.name }}</h3>
      <dl><dt>Experience</dt><dd>{{ identity.profile.experience || 'No analyzed experience available.' }}</dd><dt>Key skills</dt><dd>{{ identity.profile.skills || 'No analyzed skills available.' }}</dd><dt>Pre-interview score</dt><dd>{{ identity.profile.pre_interview_score ?? 'No current score available.' }}</dd></dl>
      <h4>Areas to probe</h4>
      <ul v-if="identity.profile.areas_to_probe.length"><li v-for="area in identity.profile.areas_to_probe" :key="area.area"><strong>{{ area.area }}:</strong> {{ area.reason }}</li></ul>
      <p v-else>No lower-scoring areas are recorded.</p>
    </div>
  </section>
</template>

<style scoped>
.identity-panel { border-top: 1px solid #d8e2ef; margin-top: 1.5rem; padding-top: 1rem; }
label { display: flex; align-items: center; gap: .5rem; }
label input { width: auto; }
dd, li { white-space: pre-wrap; overflow-wrap: anywhere; }
.matched-profile { background: #f4f7fb; padding: 1rem; border-radius: .5rem; }
</style>
