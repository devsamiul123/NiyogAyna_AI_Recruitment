import { ref, shallowRef } from 'vue'
import { request } from '../services/api.js'

export function useInterviewCall(options = {}) {
  const rtc = options.rtc || globalThis
  const api = options.api || request
  const localStream = shallowRef(null)
  const remoteStream = shallowRef(null)
  const state = ref('idle')
  const error = ref('')
  const muted = ref(false)
  const cameraOff = ref(false)
  const connected = ref(false)
  let liveRoom
  let socket, peer, timer, heartbeat, config, id, role
  let wanted = false
  let version = 0
  let attempts = 0
  let makingOffer = false
  let ignoreOffer = false
  let answering = false
  let pendingCandidates = []
  const schedule = options.schedule || setTimeout
  const cancel = options.cancel || clearTimeout
  const interval = options.interval || setInterval
  const clear = options.clear || clearInterval
  function send(type, data) {
    if (socket?.readyState === 1) socket.send(JSON.stringify({ type, ...(data === undefined ? {} : { data }) }))
  }
  function closePeer() {
    if (peer) { peer.onconnectionstatechange = null; peer.onnegotiationneeded = null; peer.onicecandidate = null; peer.close() }
    peer = null
    pendingCandidates = []
    makingOffer = ignoreOffer = answering = false
    remoteStream.value = null
    connected.value = false
  }
  function buildPeer() {
    closePeer()
    const pc = new rtc.RTCPeerConnection(config)
    peer = pc
    for (const track of localStream.value.getTracks()) pc.addTrack(track, localStream.value)
    pc.ontrack = ({ track, streams }) => {
      if (peer !== pc) return
      if (streams?.[0]) remoteStream.value = streams[0]
      else {
        if (!remoteStream.value) remoteStream.value = new rtc.MediaStream()
        remoteStream.value.addTrack(track)
      }
    }
    pc.onicecandidate = ({ candidate }) => { if (peer === pc) send('candidate', candidate?.toJSON ? candidate.toJSON() : candidate) }
    pc.onconnectionstatechange = () => {
      if (peer !== pc) return
      connected.value = pc.connectionState === 'connected'
      state.value = pc.connectionState
      if (pc.connectionState === 'failed') {
        error.value = 'Media could not connect. Check that both devices can reach each other or configure a TURN relay.'
        reconnect()
      }
      if (pc.connectionState === 'disconnected') {
        if (timer) cancel(timer)
        timer = schedule(() => { if (wanted && peer === pc && pc.connectionState !== 'connected') reconnect() }, 5000)
      }
    }
    pc.onnegotiationneeded = async () => {
      try {
        makingOffer = true
        await pc.setLocalDescription()
        if (peer === pc) send('description', pc.localDescription)
      } catch { if (peer === pc) error.value = 'Call negotiation failed. Use Reconnect to try again.' }
      finally { if (peer === pc) makingOffer = false }
    }
    state.value = 'connecting'
  }
  async function receive(message) {
    if (message.type === 'ready') { attempts = 0; error.value = ''; state.value = 'waiting for participant'; if (message.peer_present) buildPeer(); return }
    if (message.type === 'peer-joined') { buildPeer(); return }
    if (message.type === 'peer-left') { closePeer(); state.value = 'waiting for participant'; return }
    if (message.type === 'pong') return
    if (!peer) buildPeer()
    const pc = peer
    if (message.type === 'description') {
      const description = message.data
      const ready = !makingOffer && (pc.signalingState === 'stable' || answering)
      const collision = description.type === 'offer' && !ready
      ignoreOffer = role !== 'candidate' && collision
      if (ignoreOffer) return
      answering = description.type === 'answer'
      await pc.setRemoteDescription(description)
      answering = false
      for (const candidate of pendingCandidates) await pc.addIceCandidate(candidate)
      pendingCandidates = []
      if (description.type === 'offer') { await pc.setLocalDescription(); if (peer === pc) send('description', pc.localDescription) }
    } else if (message.type === 'candidate' && !ignoreOffer) {
      if (pc.remoteDescription) await pc.addIceCandidate(message.data)
      else if (pendingCandidates.length < 100) pendingCandidates.push(message.data)
    }
  }
  async function openSocket() {
    if (!wanted) return false
    const current = version
    state.value = 'connecting'
    let ticket
    try {
      const value = await api('/interview-sessions/' + id + '/signal-ticket', { method: 'POST' })
      ticket = value.ticket
      if (!ticket) throw new Error('Call authentication could not be prepared. Reload the room and try again.')
    } catch (exception) {
      if (current !== version || !wanted) return false
      error.value = exception.message || 'Call signaling is unavailable. Try reconnecting.'
      if ([401, 403, 404, 409].includes(exception.status)) {
        wanted = false
        state.value = 'disconnected'
        releaseMedia()
      } else {
        state.value = 'reconnecting'
        timer = schedule(openSocket, Math.min(30000, 1000 * 2 ** attempts++))
      }
      return false
    }
    if (current !== version || !wanted) return false
    const scheme = rtc.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const ws = new rtc.WebSocket(scheme + '//' + rtc.location.host + '/api/v1/interview-sessions/' + id + '/signal', ['niyogayna-call', 'ticket.' + ticket])
    socket = ws
    state.value = 'connecting'
    let sequence = Promise.resolve()
    ws.onopen = () => {
      if (socket !== ws || current !== version) return
      if (heartbeat) clear(heartbeat)
      heartbeat = interval(() => send('ping'), 5000)
    }
    ws.onmessage = ({ data }) => {
      sequence = sequence.then(async () => {
        if (socket === ws && current === version && wanted) await receive(JSON.parse(data))
      }).catch(() => { if (socket === ws) error.value = 'Call connection failed. Use Reconnect to recover.' })
    }
    ws.onerror = () => { if (socket === ws) error.value = 'Signaling connection interrupted. Check the HTTP address and network connection.' }
    ws.onclose = ({ code }) => {
      if (socket !== ws || current !== version || !wanted) return
      if (heartbeat) clear(heartbeat)
      heartbeat = null
      closePeer()
      if ([1008, 4009].includes(code)) {
        wanted = false
        error.value = code === 4009 ? 'This participant is already connected in another tab. Leave that call before joining here.' : 'The session ended or access expired. Reload the session before joining again.'
        state.value = 'disconnected'
        releaseMedia()
      } else {
        state.value = 'reconnecting'
        if (code === 1006) error.value = 'Call signaling was interrupted. Reconnect or reload the room to try again.'
        timer = schedule(openSocket, Math.min(30000, 1000 * 2 ** attempts++))
      }
    }
    return true
  }
  async function connect(sessionId, participantRole, video = true) {
    disconnect()
    id = sessionId
    role = participantRole
    const current = version
    state.value = 'requesting devices'
    error.value = ''
    try {
      if (!rtc.navigator?.mediaDevices?.getUserMedia || !rtc.RTCPeerConnection) throw { name: 'Unsupported' }
      const stream = await rtc.navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video })
      if (current !== version) { stream.getTracks().forEach((track) => track.stop()); return false }
      localStream.value = stream
      config = await api('/interview-sessions/' + id + '/rtc-config')
      if (current !== version) return false
      muted.value = false
      cameraOff.value = !video
      wanted = true
      if (config.transport === 'livekit') {
        const credentials = await api('/interview-sessions/' + id + '/livekit-token', { method: 'POST' })
        if (current !== version) return false
        const { joinLiveKit } = await import('../features/interviews/livekit.js')
        if (current !== version) return false
        const joined = await joinLiveKit(credentials, stream, role, (update) => {
          if (current !== version) return
          if ('remote' in update) remoteStream.value = update.remote
          state.value = update.state
          connected.value = update.connected
          if (update.error) error.value = update.error
        })
        if (current !== version) { joined.disconnect(); return false }
        liveRoom = joined
        return true
      }
      return await openSocket()
    } catch (exception) {
      if (current !== version) return false
      releaseMedia()
      error.value = exception.name === 'NotAllowedError' ? 'Allow camera and microphone access, then try again.'
        : exception.name === 'NotFoundError' ? 'A camera or microphone was not found. Try audio-only or check your devices.'
        : exception.name === 'NotReadableError' ? 'A device is busy or unavailable. Close other camera apps and try again.'
        : exception.name === 'Unsupported' ? 'Camera and microphone are unavailable. Enable this HTTP origin as secure in your browser, then restart it.'
        : exception.message || 'Could not connect the call. Check your devices and try again.'
      state.value = 'disconnected'
      return false
    }
  }
  function mute() {
    muted.value = !muted.value
    for (const track of localStream.value?.getAudioTracks() || []) track.enabled = !muted.value
  }
  function camera() {
    cameraOff.value = !cameraOff.value
    for (const track of localStream.value?.getVideoTracks() || []) track.enabled = !cameraOff.value
  }
  function reconnect() {
    if (!wanted || !localStream.value) return
    if (config?.transport === 'livekit') { connect(id, role, !cameraOff.value); return }
    version++
    if (timer) cancel(timer)
    if (heartbeat) clear(heartbeat)
    socket?.close()
    socket = null
    closePeer()
    state.value = 'reconnecting'
    timer = schedule(openSocket, 1500)
  }
  function releaseMedia() { localStream.value?.getTracks().forEach((track) => track.stop()); localStream.value = null }
  function disconnect() {
    wanted = false
    version++
    if (timer) cancel(timer)
    if (heartbeat) clear(heartbeat)
    timer = heartbeat = null
    socket?.close()
    socket = null
    liveRoom?.disconnect()
    liveRoom = null
    closePeer()
    releaseMedia()
    state.value = 'idle'
  }
  return { localStream, remoteStream, state, error, muted, cameraOff, connected, connect, mute, camera, reconnect, disconnect }
}
