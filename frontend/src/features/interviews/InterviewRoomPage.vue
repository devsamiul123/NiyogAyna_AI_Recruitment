<script setup>
import IdentityPanel from './IdentityPanel.vue'
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useInterviewSession } from '../../composables/useInterviewSession.js'
import { useInterviewCall } from '../../composables/useInterviewCall.js'
import { useInterviewTranscript } from '../../composables/useInterviewTranscript.js'
const transcript = useInterviewTranscript()
const { turns, pending, unsent, errors: transcriptErrors, error: transcriptError, capturing, loaded: transcriptLoaded } = transcript
const consentBusy = ref(false)
const call = useInterviewCall()
const { localStream, remoteStream, state, error: callError, muted, cameraOff, connected } = call
const localVideo = ref(null)
const remoteVideo = ref(null)
const useCamera = ref(true)
const route = useRoute()
const room = useInterviewSession()
const { session, error, busy, loading } = room
watch(() => route.params.sessionId, (id) => { call.disconnect(); room.load(id) }, { immediate: true })
watch([localStream, localVideo], async () => { await nextTick(); if (localVideo.value) localVideo.value.srcObject = localStream.value })
watch([remoteStream, remoteVideo], async () => { await nextTick(); if (remoteVideo.value) remoteVideo.value.srcObject = remoteStream.value })
watch(() => session.value?.status, (status) => { if (status === 'completed') call.disconnect() })
async function joinCall() { if (await room.act('join')) await call.connect(session.value.id, session.value.role, useCamera.value) }
async function endInterview() { await transcript.stopCapture(); if (await room.act('end')) call.disconnect() }
async function changeConsent(event) {
  consentBusy.value = true
  try { await transcript.consent(event.target.checked); await room.refresh() }
  catch (exception) { transcriptError.value = exception.message }
  finally { consentBusy.value = false }
}
watch(() => session.value?.id, (id) => { if (id) transcript.load(session.value) })
watch([localStream, transcriptLoaded, () => session.value?.status, () => JSON.stringify(session.value?.transcription_consent)], async () => {
  const value = session.value
  if (transcriptLoaded.value && value?.status === 'in_progress' && localStream.value && ['interviewer', 'candidate'].every((role) => value.transcription_consent?.[role]?.enabled)) await transcript.startCapture(localStream.value, value)
  else await transcript.stopCapture()
})
onUnmounted(() => { transcript.stop(); call.disconnect(); room.stop() })
</script>

<template>
  <header class="page-header"><h1>Interview room</h1></header>
  <p v-if="loading" role="status">Loading session…</p>
  <p v-if="error" class="notice error" role="alert">{{ error }}</p>
  <section v-if="session" class="panel">
    <h2>{{ session.job_title }} · {{ session.candidate_name }}</h2>
    <p>{{ session.status.replace('_', ' ') }} · {{ new Date(session.scheduled_at).toLocaleString() }}</p>
    <p>Interviewer: {{ session.interviewer_joined_at ? 'Joined' : 'Waiting' }} · Candidate: {{ session.candidate_joined_at ? 'Joined' : 'Waiting' }}</p>
    <p v-if="!session.candidate_account_linked" class="notice">A candidate account must be explicitly linked before both participants can join.</p>
    <p v-if="callError" class="notice error" role="alert">{{ callError }}</p>
    <p role="status">Call: {{ state }}</p>
    <div v-if="session.status !== 'completed'" class="interview-video-grid">
      <div><video ref="localVideo" autoplay playsinline muted></video><p>You · {{ session.role }}</p></div>
      <div><video ref="remoteVideo" autoplay playsinline></video><p>{{ connected ? 'Other participant' : 'Waiting for the other participant' }}</p></div>
    </div>
    <label v-if="!localStream && session.status !== 'completed'" class="interview-camera-choice"><input v-model="useCamera" type="checkbox" /> Use camera (uncheck for an audio-only call)</label>
    <div class="actions" v-if="session.status !== 'completed'">
      <button v-if="!localStream" :disabled="busy" @click="joinCall">Join call</button>
      <template v-else><button class="secondary" @click="call.mute">{{ muted ? 'Unmute microphone' : 'Mute microphone' }}</button><button v-if="useCamera" class="secondary" @click="call.camera">{{ cameraOff ? 'Turn camera on' : 'Turn camera off' }}</button><button class="secondary" @click="call.reconnect">Reconnect</button><button class="secondary" @click="call.disconnect">Leave call</button></template>
      <button v-if="session.role === 'interviewer' && session.status === 'scheduled'" :disabled="busy || !connected || !session.interviewer_joined_at || !session.candidate_joined_at" @click="room.act('start')">Start interview</button>
      <button v-if="session.role === 'interviewer'" class="secondary" :disabled="busy" @click="endInterview">End interview</button>
    </div>
    <section class="interview-transcript">
      <h2>Interview transcript</h2>
      <label v-if="session.status !== 'completed'" class="interview-camera-choice"><input type="checkbox" :checked="!!session.transcription_consent?.[session.role]?.enabled" :disabled="consentBusy" @change="changeConsent" /> I consent to local audio capture and transcription for this interview. I can stop capture by withdrawing consent.</label>
      <p class="muted">Both participants must consent before capture starts. Only microphone audio is sent to this server for local speech recognition; no cloud transcription service is used.</p>
      <p role="status">{{ capturing ? 'Capturing your microphone' : 'Capture stopped or waiting for consent/start' }} · {{ pending }} processing · {{ unsent }} unsent chunks in this browser</p>
      <p v-if="transcriptError" class="notice error" role="alert">{{ transcriptError }}</p>
      <button v-if="unsent" class="secondary" @click="transcript.refresh">Retry pending uploads</button>
      <button v-if="unsent" class="secondary" @click="transcript.clearUnsent">Discard unsent local audio</button>
      <p v-if="!turns.length">No speech turns saved yet.</p>
      <ol class="interview-turns"><li v-for="turn in turns" :key="turn.id"><strong>{{ turn.speaker }} · {{ (turn.start_ms / 1000).toFixed(1) }}–{{ (turn.end_ms / 1000).toFixed(1) }} s</strong><p>{{ turn.text }}</p></li></ol>
      <div v-for="item in transcriptErrors" :key="item.id" class="notice error"><p>{{ item.speaker }}: {{ item.error }}</p><button v-if="item.can_retry" class="secondary" @click="transcript.retry(item.id)">Retry transcription</button><button v-if="item.can_discard" class="secondary" @click="transcript.discard(item.id)">Discard failed audio</button></div>
    </section>
    <IdentityPanel :session="session" :video="localVideo" :camera-off="cameraOff" />
    <dl><dt>Started</dt><dd>{{ session.started_at ? new Date(session.started_at).toLocaleString() : 'Not started' }}</dd><dt>Ended</dt><dd>{{ session.ended_at ? new Date(session.ended_at).toLocaleString() : 'Not ended' }}</dd></dl>
    <RouterLink :to="session.role === 'candidate' ? '/candidate/interviews' : '/interviews'">Back to sessions</RouterLink>
  </section>
</template>

<style scoped>
.interview-transcript { margin-top: 1.5rem; border-top: 1px solid #d8e2ef; padding-top: 1rem; }
.interview-turns { max-height: 28rem; overflow-y: auto; padding-left: 1.5rem; }
.interview-turns p { white-space: pre-wrap; overflow-wrap: anywhere; }
.interview-video-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1rem; margin: 1rem 0; }
video { width: 100%; min-height: 200px; max-height: 360px; background: #152337; border-radius: .6rem; object-fit: contain; }
.interview-camera-choice { display: flex; gap: .5rem; align-items: center; margin: 1rem 0; }
.interview-camera-choice input { width: auto; }
@media (max-width: 700px) { .interview-video-grid { grid-template-columns: 1fr; } }
</style>
