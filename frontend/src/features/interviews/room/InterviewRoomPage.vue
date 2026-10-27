<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import IdentityPanel from './IdentityPanel.vue'
import { useInterviewSession } from './useInterviewSession.js'
import { useInterviewCall } from './useInterviewCall.js'
import { useInterviewTranscript } from './useInterviewTranscript.js'

const route = useRoute()
defineProps({ guestAccess: Boolean })
const room = useInterviewSession()
const call = useInterviewCall()
const transcript = useInterviewTranscript()
const { session, error, busy, loading } = room
const { localStream, remoteStream, state, error: callError, muted, cameraOff, connected } = call
const {
  turns,
  pending,
  discarded,
  unsent,
  errors: transcriptErrors,
  error: transcriptError,
  capturing,
  loaded: transcriptLoaded
} = transcript
const localVideo = ref(null)
const remoteVideo = ref(null)
const videoReady = ref(false)
const useCamera = ref(true)
const consentBusy = ref(false)
const ending = ref(false)
const sideTab = ref('profile')
const clock = ref(Date.now())
const clockTimer = setInterval(() => {
  clock.value = Date.now()
}, 1000)
const insecure = globalThis.isSecureContext === false
const elapsed = computed(() => {
  if (!session.value?.started_at) return 'Not started'
  const end = session.value.ended_at ? new Date(session.value.ended_at).getTime() : clock.value
  const seconds = Math.max(0, Math.floor((end - new Date(session.value.started_at).getTime()) / 1000))
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
})
const subtitle = computed(() => {
  const latest = turns.value[0]
  if (session.value?.role !== 'interviewer' || !latest || !session.value?.started_at || session.value.status !== 'in_progress') return null
  const end = new Date(session.value.started_at).getTime() + latest.end_ms
  return clock.value - end <= 15000 ? latest : null
})
const transcriptStatus = computed(() =>
  session.value?.status === 'completed'
    ? pending.value || unsent.value
      ? 'Saving final captions'
      : 'Transcript saved'
    : capturing.value ||
        (session.value?.role === 'candidate' &&
          session.value?.status === 'in_progress' &&
          connected.value &&
          ['interviewer', 'candidate'].every((role) => session.value.transcription_consent?.[role]?.enabled))
      ? 'Live captions'
      : 'Waiting for consent and start'
)
watch(
  () => route.params.sessionId,
  (id) => {
    call.disconnect()
    room.load(id)
  },
  { immediate: true }
)
watch([localStream, localVideo], async () => {
  videoReady.value = false
  await nextTick()
  if (localVideo.value) {
    localVideo.value.srcObject = localStream.value
    localVideo.value.play().catch(() => {})
  }
})
watch([remoteStream, remoteVideo], async () => {
  await nextTick()
  if (remoteVideo.value) {
    remoteVideo.value.srcObject = remoteStream.value
    remoteVideo.value.play().catch(() => {})
  }
})
watch(
  () => session.value?.id,
  (id) => {
    if (id) transcript.load(session.value)
    else call.disconnect()
  }
)
watch(
  [
    localStream,
    remoteStream,
    connected,
    transcriptLoaded,
    ending,
    () => session.value?.status,
    () => session.value?.transcription_configured,
    () => JSON.stringify(session.value?.transcription_consent)
  ],
  async () => {
    const value = session.value
    if (!value) return
    transcript.updateSession(value)
    if (value.status === 'completed') call.disconnect()
    if (
      !ending.value &&
      transcriptLoaded.value &&
      value.role === 'interviewer' &&
      value.status === 'in_progress' &&
      value.transcription_configured !== false &&
      connected.value &&
      localStream.value &&
      remoteStream.value &&
      ['interviewer', 'candidate'].every((role) => value.transcription_consent?.[role]?.enabled)
    )
      await transcript.startCapture(localStream.value, remoteStream.value, value)
    else await transcript.stopCapture()
  }
)
watch([() => turns.value[0]?.id, sideTab], async () => {
  await nextTick()
  if (sideTab.value === 'transcript') document.querySelector('.transcript-content')?.scrollTo({ top: 0 })
})
async function joinCall() {
  if (await room.act('join')) await call.connect(session.value.id, session.value.role, useCamera.value)
}
async function endInterview() {
  ending.value = true
  await transcript.stopCapture()
  if (await room.act('end')) call.disconnect()
  ending.value = false
}
async function changeConsent(event) {
  consentBusy.value = true
  try {
    await transcript.consent(event.target.checked)
    await room.refresh()
  } catch (exception) {
    transcriptError.value = exception.message
  } finally {
    consentBusy.value = false
  }
}
onUnmounted(() => {
  clearInterval(clockTimer)
  transcript.stop()
  call.disconnect()
  room.stop()
})
</script>

<template>
  <section class="interview-room">
    <header class="room-header">
      <div>
        <RouterLink :to="session?.role === 'candidate' ? '/candidate/interviews' : '/interviews'" class="room-back"
          >← Sessions</RouterLink
        >
        <h1>{{ session?.candidate_name || 'Interview room' }}</h1>
        <p>{{ session?.job_title }}</p>
      </div>
      <div v-if="session" class="room-state">
        <span v-if="session.synthetic" class="pill">Dummy interview</span
        ><span class="pill">{{ session.status.replace('_', ' ') }}</span
        ><strong>{{ elapsed }}</strong
        ><small>{{ state }}</small>
      </div>
    </header>
    <p v-if="loading" role="status">Loading session…</p>
    <p v-if="error || callError" class="notice error" role="alert">{{ error || callError }}</p>
    <p v-if="insecure" class="notice error" role="alert">
      This HTTP address is not a secure browser context. Enable the exact HTTP origin as secure in this device's browser
      settings, then restart the browser and reload the room.
    </p>
    <div v-if="session" class="room-body" :class="{ 'guest-room': guestAccess }">
      <div class="room-call">
        <div class="video-stage">
          <video
            ref="remoteVideo"
            autoplay
            playsinline
            class="remote-video"
            aria-label="Other participant video"
          ></video>
          <div v-if="!remoteStream" class="video-placeholder">
            <span class="avatar">{{
              (session.role === 'interviewer' ? session.candidate_name : 'Interviewer').slice(0, 1)
            }}</span
            ><strong>{{
              session.status === 'completed' ? 'Interview completed' : 'Waiting for the other participant'
            }}</strong
            ><small v-if="!localStream && session.status !== 'completed'">Join when you’re ready</small>
          </div>
          <span class="participant-label">{{
            session.role === 'interviewer' ? session.candidate_name : 'Interviewer'
          }}</span>
          <div v-show="localStream" class="self-preview">
            <video
              ref="localVideo"
              autoplay
              playsinline
              muted
              aria-label="Your camera preview"
              @loadeddata="videoReady = true"
              @emptied="videoReady = false"
            ></video
            ><span>{{ cameraOff ? 'Camera off' : 'You' }}{{ muted ? ' · Muted' : '' }}</span>
          </div>
          <div v-if="subtitle" class="video-subtitle" aria-live="polite">
            <small>{{
              subtitle.speaker === 'candidate'
                ? session.candidate_name
                : subtitle.speaker === 'interviewer'
                  ? 'Interviewer'
                  : 'Mixed audio'
            }}</small
            ><span>{{ subtitle.text }}</span>
          </div>
        </div>
        <div v-if="session.status !== 'completed'" class="call-toolbar" aria-label="Call controls">
          <template v-if="!localStream"
            ><label class="inline-choice"><input v-model="useCamera" type="checkbox" /> Camera</label
            ><button :disabled="busy || insecure" @click="joinCall">Join call</button></template
          >
          <template v-else
            ><button class="secondary" :aria-pressed="muted" @click="call.mute">{{ muted ? 'Unmute' : 'Mute' }}</button
            ><button v-if="useCamera" class="secondary" :aria-pressed="cameraOff" @click="call.camera">
              {{ cameraOff ? 'Camera on' : 'Camera off' }}</button
            ><button class="secondary" @click="call.disconnect">Leave</button
            ><button v-if="!connected" class="secondary" @click="call.reconnect">Reconnect</button></template
          >
          <button
            v-if="session.role === 'interviewer' && session.status === 'scheduled'"
            :disabled="busy || !connected || !session.interviewer_joined_at || !session.candidate_joined_at"
            @click="room.act('start')"
          >
            Start interview
          </button>
          <button
            v-if="session.role === 'interviewer'"
            class="danger end-button"
            :disabled="busy || ending"
            @click="endInterview"
          >
            End interview
          </button>
        </div>
        <div class="caption-controls">
          <p v-if="session.transcription_configured === false" class="notice">Transcription is unavailable. Ask the administrator to configure AssemblyAI.</p>
          <label v-if="session.status !== 'completed'" class="inline-choice"
            ><input
              type="checkbox"
              :checked="!!session.transcription_consent?.[session.role]?.enabled"
              :disabled="consentBusy || (session.transcription_configured === false && !session.transcription_consent?.[session.role]?.enabled)"
              @change="changeConsent"
            />
            I consent to microphone transcription by AssemblyAI (cloud).</label
          >
          <span v-if="session.role === 'interviewer'" role="status" class="caption-state"
            >{{ transcriptStatus
            }}<template v-if="pending || unsent"> · {{ pending }} processing · {{ unsent }} unsent</template></span
          >
          <small v-if="session.status !== 'completed'"
            >Both participants must consent. Speaker labels come from separate audio tracks. AssemblyAI transcribes supported languages; Universal streaming does not support Bangla.
            Withdraw anytime.</small
          >
          <p v-if="transcriptError" class="notice error" role="alert">{{ transcriptError }}</p>
        </div>
      </div>
      <aside v-if="!guestAccess" class="room-sidebar">
        <div class="room-tabs" aria-label="Interview details">
          <button :class="{ selected: sideTab === 'profile' }" @click="sideTab = 'profile'">
            {{ session.role === 'interviewer' ? 'Candidate' : 'Identity' }}</button
          ><button v-if="session.role === 'interviewer'" :class="{ selected: sideTab === 'transcript' }" @click="sideTab = 'transcript'">
            Transcript <span v-if="turns.length">{{ turns.length }}</span>
          </button>
        </div>
        <div v-show="sideTab === 'profile'" class="room-side-content">
          <IdentityPanel v-if="!guestAccess" :session="session" :video="localVideo" :video-ready="videoReady" :camera-off="cameraOff" />
          <p v-if="!guestAccess && !session.candidate_account_linked" class="notice">
            The candidate can join using a private invitation link or an assigned account.
          </p>
        </div>
        <section v-if="session.role === 'interviewer'" v-show="sideTab === 'transcript'" class="room-side-content transcript-content">
          <p v-if="discarded" class="notice">{{ discarded }} audio chunks were automatically discarded after recognition failed. The saved transcript has gaps.</p><p v-if="!turns.length" class="muted">Captions appear here as you speak.</p>
          <ol class="room-turns">
            <li v-for="turn in turns" :key="turn.id">
              <div>
                <select
                  v-if="session.role === 'interviewer'"
                  :value="turn.speaker"
                  :aria-label="'Speaker for turn at ' + turn.start_ms"
                  @change="transcript.labelTurn(turn, $event.target.value)"
                >
                  <option v-if="turn.speaker === 'mixed'" value="mixed" disabled>Mixed audio</option>
                  <option value="interviewer">Interviewer</option>
                  <option value="candidate">Candidate</option></select
                ><strong v-else>{{
                  turn.speaker === 'interviewer'
                    ? 'Interviewer'
                    : turn.speaker === 'candidate'
                      ? session.candidate_name
                      : 'Mixed audio'
                }}</strong
                ><small
                  >{{ Math.floor(turn.start_ms / 60000) }}:{{
                    String(Math.floor(turn.start_ms / 1000) % 60).padStart(2, '0')
                  }}</small
                >
              </div>
              <p>{{ turn.text }}</p>
            </li>
          </ol>
          <div v-if="unsent" class="actions">
            <button class="secondary" @click="transcript.refresh">Retry uploads</button
            ><button class="secondary" @click="transcript.clearUnsent">Discard unsent audio</button>
          </div>
          <div v-for="item in transcriptErrors" :key="item.id" class="transcript-failure">
            <p role="alert">{{ item.speaker === 'mixed' ? 'Call audio' : item.speaker }}: {{ item.error }}</p>
            <div class="actions">
              <button v-if="item.can_retry" class="secondary" @click="transcript.retry(item.id)">Retry</button
              ><button v-if="item.can_discard" class="secondary" @click="transcript.discard(item.id)">
                Discard audio
              </button>
            </div>
          </div>
        </section>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.interview-room {
  height: 100%;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.room-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-shrink: 0;
}
.room-header h1 {
  font-size: 22px;
  margin: 4px 0;
}
.room-header p,
.notice {
  margin: 0;
}
.room-back,
.room-header p {
  color: #64748b;
  font-size: 12px;
}
.room-state {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.room-state small {
  color: #64748b;
}
.room-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 310px;
  gap: 16px;
}
.room-call {
  display: flex;
  flex-direction: column;
  min-height: 0;
  min-width: 0;
  gap: 12px;
}
.video-stage {
  flex: 1;
  min-height: 160px;
  position: relative;
  background: #101c2e;
  border-radius: 16px;
  overflow: hidden;
}
.remote-video {
  position: absolute;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.video-placeholder {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  color: #dbe5f2;
  padding: 20px;
  text-align: center;
}
.avatar {
  width: 64px;
  height: 64px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: #263b56;
  font-size: 28px;
}
.participant-label {
  position: absolute;
  top: 14px;
  left: 14px;
  background: #0c172bb3;
  color: #fff;
  border-radius: 6px;
  padding: 5px 9px;
  font-size: 12px;
}
.self-preview {
  position: absolute;
  right: 14px;
  bottom: 14px;
  width: clamp(100px, 22%, 190px);
  aspect-ratio: 4/3;
  background: #22334a;
  border: 2px solid #ffffff55;
  border-radius: 10px;
  overflow: hidden;
  box-shadow: 0 4px 20px #0005;
}
.self-preview video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  transform: scaleX(-1);
}
.self-preview span {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  color: white;
  background: #0008;
  font-size: 11px;
  padding: 3px 7px;
}
.video-subtitle {
  position: absolute;
  bottom: 16px;
  left: 16px;
  right: calc(clamp(100px, 22%, 190px) + 28px);
  background: #07101ee8;
  color: #fff;
  padding: 10px 14px;
  border-radius: 8px;
  max-height: 35%;
  overflow: auto;
  overflow-wrap: anywhere;
}
.video-subtitle small {
  display: block;
  color: #9abbea;
  margin-bottom: 3px;
}
.call-toolbar {
  display: flex;
  justify-content: center;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.call-toolbar button {
  font-size: 13px;
}
.end-button {
  margin-left: auto;
}
.inline-choice {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 0;
  font-size: 12px;
}
.inline-choice input {
  width: auto;
  min-height: auto;
}
.caption-controls {
  display: flex;
  gap: 5px 12px;
  flex-wrap: wrap;
  align-items: center;
  font-size: 12px;
}
.caption-controls small {
  flex-basis: 100%;
  color: #64748b;
}
.caption-state {
  color: #64748b;
  margin-left: auto;
}
.room-sidebar {
  background: #fff;
  border: 1px solid #dce2eb;
  border-radius: 12px;
  display: flex;
  flex-direction: column;
  min-height: 0;
  overflow: hidden;
}
.room-tabs {
  display: flex;
  border-bottom: 1px solid #e8edf4;
  padding: 6px;
  gap: 4px;
  flex-shrink: 0;
}
.room-tabs button {
  flex: 1;
  background: transparent;
  color: #64748b;
  font-size: 13px;
}
.room-tabs button.selected {
  background: #eaf0fa;
  color: #2456a6;
}
.room-tabs span {
  font-size: 11px;
  margin-left: 4px;
}
.room-side-content {
  padding: 16px;
  overflow-y: auto;
  min-height: 0;
  overflow-wrap: anywhere;
}
.room-turns {
  list-style: none;
  padding: 0;
  margin: 0;
}
.room-turns li {
  margin-bottom: 18px;
}
.room-turns li > div {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 12px;
  margin-bottom: 5px;
}
.room-turns select {
  width: auto;
  padding: 3px 6px;
  min-height: 28px;
  font-size: 12px;
}
.room-turns small {
  color: #64748b;
}
.room-turns p {
  white-space: pre-wrap;
  font-size: 13px;
  line-height: 1.6;
}
.transcript-failure {
  font-size: 12px;
  color: #913c30;
  border-top: 1px solid #e8edf4;
  padding-top: 12px;
  margin-top: 12px;
}
@media (max-width: 1050px) {
  .room-body {
    grid-template-columns: minmax(0, 1fr) 270px;
    gap: 12px;
  }
}
@media (max-width: 760px) {
  .room-body {
    grid-template-columns: 1fr;
    grid-template-rows: minmax(0, 1fr) minmax(120px, 30%);
  }
  .room-header h1 {
    font-size: 18px;
  }
  .room-state {
    gap: 6px;
    max-width: 130px;
    font-size: 12px;
  }
  .room-state small {
    display: none;
  }
  .room-side-content {
    padding: 12px;
  }
  .video-subtitle {
    font-size: 12px;
    padding: 6px 8px;
  }
  .caption-state {
    margin-left: 0;
  }
}
.room-body.guest-room { grid-template-columns: minmax(0, 1fr); }
</style>
