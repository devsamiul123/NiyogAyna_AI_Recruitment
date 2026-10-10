import assert from 'node:assert/strict'
import test from 'node:test'
import { useInterviewCall } from '../src/composables/useInterviewCall.js'
const flush = async () => { for (let i = 0; i < 4; i++) await new Promise((resolve) => setImmediate(resolve)) }
function fixture() {
  const tracks = ['audio', 'video'].map((kind) => ({ kind, enabled: true, stopped: false, stop() { this.stopped = true } }))
  const stream = { getTracks: () => tracks, getAudioTracks: () => tracks.filter((track) => track.kind === 'audio'), getVideoTracks: () => tracks.filter((track) => track.kind === 'video') }
  const sockets = [], peers = [], timers = new Map()
  let number = 0
  class Socket {
    constructor(url) { this.url = url; this.readyState = 1; this.sent = []; sockets.push(this); queueMicrotask(() => this.onopen?.()) }
    send(value) { this.sent.push(JSON.parse(value)) }
    close() { this.readyState = 3; this.closed = true; this.onclose?.({ code: 1000 }) }
    message(value) { this.onmessage?.({ data: JSON.stringify(value) }) }
  }
  class Peer {
    constructor() { this.tracks = []; this.signalingState = 'stable'; this.connectionState = 'new'; this.ice = []; peers.push(this) }
    addTrack(track) { this.tracks.push(track); queueMicrotask(() => this.onnegotiationneeded?.()) }
    async setLocalDescription() { this.localDescription = { type: this.remoteDescription?.type === 'offer' ? 'answer' : 'offer', sdp: 'v=0' }; this.signalingState = this.localDescription.type === 'offer' ? 'have-local-offer' : 'stable' }
    async setRemoteDescription(value) { this.remoteDescription = value; this.signalingState = value.type === 'offer' ? 'have-remote-offer' : 'stable' }
    async addIceCandidate(value) { this.ice.push(value) }
    close() { this.closed = true }
  }
  const rtc = { location: { protocol: 'http:', host: 'localhost:8080' }, WebSocket: Socket, RTCPeerConnection: Peer,
    navigator: { mediaDevices: { getUserMedia: async () => stream } } }
  const options = { rtc, api: async () => ({ iceServers: [] }), schedule: (fn) => { timers.set(++number, fn); return number }, cancel: (id) => timers.delete(id), interval: () => 1, clear: () => {} }
  return { rtc, options, tracks, stream, sockets, peers, timers }
}
test('call captures both media tracks, negotiates, mutes, toggles camera and releases devices', async () => {
  const f = fixture()
  const call = useInterviewCall(f.options)
  assert.equal(await call.connect('room', 'candidate'), true)
  const ws = f.sockets[0]
  assert.ok(ws.url.includes('/api/v1/interview-sessions/room/signal'))
  ws.message({ type: 'ready', peer_present: true })
  await flush()
  assert.equal(f.peers[0].tracks.length, 2)
  assert.ok(ws.sent.some((message) => message.type === 'description'))
  ws.message({ type: 'description', data: { type: 'offer', sdp: 'v=0' } })
  await flush()
  assert.equal(f.peers[0].localDescription.type, 'answer')
  call.mute()
  assert.equal(f.tracks[0].enabled, false)
  call.camera()
  assert.equal(f.tracks[1].enabled, false)
  const peer = f.peers[0]
  peer.connectionState = 'connected'
  peer.onconnectionstatechange()
  assert.equal(call.connected.value, true)
  call.disconnect()
  assert.ok(f.tracks.every((track) => track.stopped))
  assert.ok(ws.closed && peer.closed)
})
test('reconnecting signaling preserves local capture and buffers early ICE candidates', async () => {
  const f = fixture()
  const call = useInterviewCall(f.options)
  await call.connect('room', 'interviewer')
  const ws = f.sockets[0]
  ws.message({ type: 'ready', peer_present: true })
  await flush()
  ws.message({ type: 'candidate', data: { candidate: 'early' } })
  await flush()
  assert.equal(f.peers[0].ice.length, 0)
  ws.message({ type: 'description', data: { type: 'answer', sdp: 'v=0' } })
  await flush()
  assert.equal(f.peers[0].ice[0].candidate, 'early')
  call.reconnect()
  assert.ok(f.tracks.every((track) => !track.stopped))
  assert.equal(f.timers.size, 1)
  call.disconnect()
})
test('device denial and superseded capture never leave devices running', async () => {
  const f = fixture()
  f.rtc.navigator.mediaDevices.getUserMedia = async () => { throw { name: 'NotAllowedError' } }
  const call = useInterviewCall(f.options)
  assert.equal(await call.connect('room', 'candidate'), false)
  assert.ok(call.error.value.includes('Allow camera and microphone'))
  let release
  f.rtc.navigator.mediaDevices.getUserMedia = () => new Promise((resolve) => { release = resolve })
  const pending = call.connect('room', 'candidate')
  call.disconnect()
  release(f.stream)
  assert.equal(await pending, false)
  assert.ok(f.tracks.every((track) => track.stopped))
})
