<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useInterviewIdentity } from '../../composables/useInterviewIdentity.js'
const props = defineProps({ session: { type: Object, required: true }, video: Object, videoReady: Boolean, cameraOff: Boolean })
const flow = useInterviewIdentity()
const { identity, busy, error } = flow
const consent = ref(false)
const sections = { personal_info: 'About', skills: 'Skills', experience: 'Experience', education: 'Education', projects: 'Projects', certifications: 'Certifications', extracurricular: 'Activities', others: 'Other details' }
const reason = computed(() => ({
  not_checked: identity.value?.enrolled ? 'Waiting for a camera check' : 'No face reference enrolled',
  reference_match: 'Face reference matched', low_similarity: 'Low similarity — confirm manually',
  no_face: 'No clear face visible', multiple_faces: 'Multiple faces visible', camera_off: 'Camera off',
  model_unavailable: 'Face model unavailable', reference_unavailable: 'Reference unavailable'
}[identity.value?.reason] || 'Identity unknown'))
watch(() => props.session.id, () => { consent.value = false; flow.load(props.session) }, { immediate: true })
async function removeReference() { await flow.withdraw(); consent.value = false }
const interval = setInterval(() => {
  if (props.session.role === 'candidate' && props.session.status !== 'completed' && props.session.candidate_joined_at && identity.value?.enrolled && !busy.value) flow.observe(props.cameraOff ? null : props.video)
}, 5000)
onUnmounted(() => { clearInterval(interval); flow.stop() })
</script>

<template>
  <section class="identity-panel">
    <div class="identity-state"><span class="identity-dot" :class="{ matched: identity?.state === 'matched' }"></span><strong role="status">{{ reason }}</strong></div>
    <p v-if="error" class="notice error" role="alert">{{ error }}</p>
    <template v-if="session.role === 'candidate'">
      <h2>Face check</h2>
      <p class="muted">Optional. Face the camera in good light to save your reference.</p>
      <template v-if="session.status !== 'completed'">
        <label><input v-model="consent" type="checkbox" :disabled="busy" /> I consent to face matching and encrypted descriptor storage for 30 days.</label>
        <button :disabled="busy || !consent || !videoReady || cameraOff || !session.candidate_joined_at" @click="flow.observe(video, true)">{{ busy ? 'Checking…' : identity?.enrolled ? 'Replace reference' : 'Save face reference' }}</button>
      </template>
      <div v-if="identity?.enrolled" class="actions"><button v-if="session.status !== 'completed'" class="secondary" :disabled="busy" @click="flow.observe(cameraOff ? null : video)">Check now</button><button class="secondary" :disabled="busy" @click="removeReference">Withdraw & delete</button></div>
      <details><summary>Privacy and face matching</summary><p>Camera images stay in your browser. Only your face descriptor is stored, encrypted, on this server. Checks run every five seconds. Withdrawal deletes the reference and clears matches. Self-enrollment does not independently prove identity or prevent spoofing.</p><p v-if="identity?.enrolled">Expires {{ new Date(identity.reference_expires_at).toLocaleDateString() }}.</p></details>
    </template>
    <template v-else-if="identity?.profile">
      <div class="profile-heading"><h2>{{ identity.profile.name }}</h2><p>{{ identity.profile.email }}</p><small>{{ identity.profile.cv_filename || 'No candidate CV linked' }}</small></div>
      <div v-if="identity.profile.pre_interview_score != null" class="profile-score"><span>Pre-interview score</span><strong>{{ identity.profile.pre_interview_score }}<small>/100</small></strong></div>
      <section v-if="identity.profile.areas_to_probe.length" class="profile-section"><h3>Areas to explore</h3><ul><li v-for="area in identity.profile.areas_to_probe" :key="area.area"><strong>{{ area.area }}</strong><p>{{ area.reason }}</p></li></ul></section>
      <template v-for="(title, key) in sections" :key="key"><section v-if="identity.profile.summary?.[key]" class="profile-section"><h3>{{ title }}</h3><p>{{ identity.profile.summary[key] }}</p></section></template>
      <p v-if="!Object.values(identity.profile.summary || {}).some(Boolean)" class="muted">No analyzed CV details available.</p>
      <details><summary>About the face check</summary><p>Face matching is optional and compares a self-enrolled reference. Confirm identity manually when needed. The CV above belongs to the scheduled candidate.</p><p v-if="identity.similarity != null">Similarity {{ identity.similarity.toFixed(3) }} · threshold {{ identity.threshold }}. This is not a probability.</p></details>
    </template>
  </section>
</template>

<style scoped>
.identity-state { display: flex; align-items: center; gap: 7px; font-size: 12px; color: #64748b; margin-bottom: 18px; }
.identity-dot { width: 7px; height: 7px; border-radius: 50%; background: #94a3b8; flex-shrink: 0; }
.identity-dot.matched { background: #26967e; }
.profile-heading h2 { margin-bottom: 5px; }
.profile-heading p, .profile-heading small { color: #64748b; font-size: 12px; }
.profile-score { display: flex; align-items: center; justify-content: space-between; gap: 12px; background: #eef3fa; border-radius: 9px; padding: 12px; margin: 16px 0; font-size: 12px; }
.profile-score strong { font-size: 24px; color: #2456a6; }
.profile-score small { font-size: 12px; }
.profile-section { margin-top: 20px; }
.profile-section h3 { color: #334155; font-size: 12px; margin-bottom: 7px; }
.profile-section p { white-space: pre-wrap; font-size: 13px; line-height: 1.65; }
.profile-section ul { padding-left: 18px; font-size: 12px; }
label { display: flex; gap: 7px; align-items: flex-start; margin: 14px 0; font-size: 12px; }
label input { width: auto; min-height: auto; margin-top: 3px; }
button { font-size: 12px; }
details { margin-top: 18px; border-top: 1px solid #e8edf4; padding-top: 12px; font-size: 12px; color: #64748b; }
summary { cursor: pointer; }
details p { margin-top: 8px; }
</style>
