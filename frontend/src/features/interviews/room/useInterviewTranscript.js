import { ref } from 'vue'
import { request } from '../../../shared/services/api.js'
import { audioQueue, pcmWav } from './audio.js'

export function useInterviewTranscript(options = {}) {
  const api = options.api || request
  const rtc = options.rtc || globalThis
  const queue = options.queue || audioQueue(rtc.indexedDB)
  const turns = ref([])
  const pending = ref(0)
  const discarded = ref(0)
  const unsent = ref(0)
  const errors = ref([])
  const error = ref('')
  const capturing = ref(false)
  const loaded = ref(false)
  let id, role, context, timer
  let channels = []
  let uploading = false
  let uploadTask
  let version = 0
  let stopped = false
  let baseOffset = 0
  let storageTasks = Promise.resolve()
  let sessionStatus = 'scheduled'
  let uploadClosed = false
  const deletedSessions = new Set()
  const schedule = options.schedule || setTimeout
  const cancel = options.cancel || clearTimeout
  function uploadPending() {
    if (uploadClosed || stopped || role !== 'interviewer') return Promise.resolve()
    if (uploadTask) return uploadTask
    uploadTask = uploadStored().finally(() => {
      uploadTask = null
    })
    return uploadTask
  }
  async function uploadStored() {
    if (uploading || stopped || !id) return
    uploading = true
    const current = version
    try {
      const rows = await queue.list(id, role)
      if (current !== version || stopped) return
      unsent.value = rows.length
      for (const row of rows) {
        if (current !== version || stopped) return
        if (row.transcription_provider !== 'assemblyai') {
          await queue.remove(row.client_id)
          if (current === version) { unsent.value--; discarded.value++ }
          continue
        }
        const body = new FormData()
        body.append('transcription_provider', row.transcription_provider)
        body.append('client_id', row.client_id)
        body.append('offset_ms', String(row.offset_ms))
        if (row.mixed) body.append('mixed', 'true')
        if (row.speaker_label) body.append('speaker_label', row.speaker_label)
        body.append('file', row.blob, 'audio.wav')
        await api('/interviews/sessions/' + id + '/audio', { method: 'POST', body, timeoutMs: 30000 })
        await queue.remove(row.client_id)
        if (current === version) unsent.value--
      }
      if (current === version) error.value = ''
    } catch (exception) {
      if (!stopped && current === version) {
        if (exception.status === 404) await purgeDeletedSession(current)
        else error.value = exception.message
        if (exception.status === 409 && sessionStatus === 'completed') uploadClosed = true
      }
    } finally {
      uploading = false
    }
  }
  async function refresh() {
    if (stopped || !id || role !== 'interviewer') return
    const current = version
    try {
      const all = []
      let value
      for (let offset = 0; ; offset += 500) {
        value = await api('/interviews/sessions/' + id + '/transcript?limit=500&offset=' + offset)
        if (current !== version || stopped) return
        all.push(...value.turns)
        if (all.length >= value.total) break
      }
      turns.value = all
      pending.value = value.pending
      discarded.value = value.discarded || 0
      errors.value = value.errors
      if (!uploadClosed) uploadPending()
    } catch (exception) {
      if (!stopped && current === version) {
        if (exception.status === 404) await purgeDeletedSession(current)
        else error.value = exception.message
      }
    } finally {
      if (!stopped && current === version) {
        if (timer) cancel(timer)
        if (sessionStatus !== 'completed' || pending.value || (unsent.value && !uploadClosed))
          timer = schedule(refresh, 1000)
      }
    }
  }
  async function load(session) {
    loaded.value = false
    await stopCapture()
    version++
    if (timer) cancel(timer)
    id = session.id
    role = session.role
    sessionStatus = session.status || 'scheduled'
    uploadClosed = false
    turns.value = []
    pending.value = 0
    discarded.value = 0
    unsent.value = 0
    errors.value = []
    error.value = ''
    const current = version
    await refresh()
    if (current === version && !stopped && !deletedSessions.has(id)) loaded.value = true
  }
  async function consent(enabled) {
    if (!enabled) await stopCapture()
    await api('/interviews/sessions/' + id + '/transcription-consent', {
      method: 'POST',
      body: JSON.stringify({ enabled })
    })
  }
  async function startCapture(stream, remoteStream, session) {
    if (
      !loaded.value ||
      session.id !== id ||
      session.role !== 'interviewer' ||
      capturing.value ||
      context ||
      stopped ||
      !stream ||
      !remoteStream?.getAudioTracks().length
    )
      return
    const current = version
    sessionStatus = session.status || 'in_progress'
    try {
      if (!rtc.AudioContext || !rtc.AudioWorkletNode)
        throw new Error('Live transcription requires a browser with AudioWorklet support on HTTPS or localhost.')
      baseOffset = Math.max(0, new Date(session.server_now).getTime() - new Date(session.started_at).getTime())
      const ctx = new rtc.AudioContext({ sampleRate: 16000 })
      context = ctx
      await ctx.audioWorklet.addModule('/audio/interview-processor.js')
      if (current !== version || stopped) {
        if (context === ctx) context = null
        await ctx.close()
        return
      }
      for (const [speaker, track] of [
        ['interviewer', stream],
        ['candidate', remoteStream]
      ]) {
        const source = ctx.createMediaStreamSource(track)
        const processor = new rtc.AudioWorkletNode(ctx, 'interview-capture')
        const scope = { id, role, offset: baseOffset, speaker }
        channels.push({ source, processor })
        processor.port.onmessage = ({ data }) => {
          storageTasks = storageTasks
            .then(async () => {
              if (deletedSessions.has(scope.id)) return
              if (data.samples.length / data.sampleRate < 0.1) return
              const rows = await queue.list(scope.id, scope.role)
              if (rows.length >= 120) {
                error.value = 'Unsent audio storage is full. Restore the connection before continuing transcription.'
                schedule(stopCapture, 0)
                return
              }
              await queue.put({
                client_id: rtc.crypto.randomUUID(),
                transcription_provider: 'assemblyai',
                session_id: scope.id,
                role: scope.role,
                offset_ms: Math.round(scope.offset + (data.startFrame / data.sampleRate) * 1000),
                speaker_label: scope.speaker,
                blob: pcmWav(data.samples, data.sampleRate)
              })
              if (current === version) unsent.value = rows.length + 1
              if (current === version) uploadPending()
            })
            .catch((exception) => {
              if (current === version) error.value = exception.message
            })
        }
        source.connect(processor)
        processor.connect(ctx.destination)
      }
      await ctx.resume()
      capturing.value = true
      error.value = ''
    } catch (exception) {
      error.value = exception.message
      await stopCapture()
    }
  }
  async function stopCapture() {
    const ctx = context
    if (!ctx) return
    const capturedChannels = channels
    context = null
    channels = []
    for (const channel of capturedChannels) channel.processor.port.postMessage('flush')
    await new Promise((resolve) => schedule(resolve, 100))
    for (const channel of capturedChannels) {
      channel.source.disconnect()
      channel.processor.disconnect()
    }
    await ctx.close().catch(() => {})
    if (!context) capturing.value = false
    await storageTasks
  }
  function updateSession(session) {
    if (session.id === id) sessionStatus = session.status
  }
  async function purgeDeletedSession(current) {
    const deletedId = id
    const deletedRole = role
    deletedSessions.add(deletedId)
    uploadClosed = true
    sessionStatus = 'completed'
    loaded.value = false
    turns.value = []
    pending.value = 0
    errors.value = []
    await stopCapture()
    await storageTasks
    const rows = await queue.list(deletedId, deletedRole)
    for (const row of rows) await queue.remove(row.client_id)
    if (current === version && !stopped) {
      unsent.value = 0
      error.value = 'This interview session was deleted. Its local pending audio has been removed.'
    }
  }
  async function clearUnsent() {
    try {
      await stopCapture()
      await storageTasks
      if (uploadTask) await uploadTask
      const rows = await queue.list(id, role)
      for (const row of rows) await queue.remove(row.client_id)
      unsent.value = 0
      error.value = ''
    } catch (exception) {
      error.value = exception.message
    }
  }
  async function retry(chunkId) {
    try {
      await api('/interviews/sessions/' + id + '/audio/' + chunkId + '/retry', { method: 'POST' })
      await refresh()
    } catch (exception) {
      error.value = exception.message
    }
  }
  async function discard(chunkId) {
    try {
      await api('/interviews/sessions/' + id + '/audio/' + chunkId, { method: 'DELETE' })
      await refresh()
    } catch (exception) {
      error.value = exception.message
    }
  }
  async function labelTurn(turn, speaker) {
    const current = version
    try {
      const [chunk, index] = turn.id.split(':')
      await api('/interviews/sessions/' + id + '/transcript/' + chunk + '/' + index, {
        method: 'PATCH',
        body: JSON.stringify({ speaker })
      })
      if (stopped || current !== version) return
      error.value = ''
      await refresh()
    } catch (exception) {
      if (!stopped && current === version) error.value = exception.message
    }
  }
  async function stop() {
    await stopCapture()
    await storageTasks
    await uploadPending()
    stopped = true
    version++
    if (timer) cancel(timer)
    queue.close?.()
  }
  return {
    turns,
    pending,
    discarded,
    unsent,
    errors,
    error,
    capturing,
    loaded,
    load,
    refresh,
    consent,
    startCapture,
    stopCapture,
    updateSession,
    retry,
    discard,
    clearUnsent,
    labelTurn,
    stop
  }
}
