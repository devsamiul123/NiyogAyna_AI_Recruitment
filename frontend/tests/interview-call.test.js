import assert from 'node:assert/strict'
import test from 'node:test'
import { useInterviewCall } from '../src/features/interviews/room/useInterviewCall.js'
const flush = async () => { for (let i = 0; i < 4; i++) await new Promise((resolve) => setImmediate(resolve)) }
function fixture() {
  const tracks = ['audio', 'video'].map((kind) => ({ kind, enabled: true, stopped: false, stop() { this.stopped = true } }))
  const stream = { getTracks: () => tracks, getAudioTracks: () => tracks.filter((track) => track.kind === 'audio'), getVideoTracks: () => tracks.filter((track) => track.kind === 'video') }
  const sockets = [], peers = [], requests = [], timers = new Map()
  let number = 0
  class Socket {
    constructor(url, protocols) { this.url = url; this.protocols = protocols; this.readyState = 1; this.sent = []; sockets.push(this); queueMicrotask(() => this.onopen?.()) }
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
  const options = { rtc, api: async (path, init) => { requests.push({ path, init }); return path.endsWith('/signal-ticket') ? { ticket: 'single-use-' + requests.length } : { iceServers: [] } }, schedule: (fn) => { timers.set(++number, fn); return number }, cancel: (id) => timers.delete(id), interval: () => 1, clear: () => {} }
  return { rtc, options, tracks, stream, sockets, peers, requests, timers }
}
test('call captures both media tracks, negotiates, mutes, toggles camera and releases devices', async () => {
  const f = fixture()
  const call = useInterviewCall(f.options)
  assert.equal(await call.connect('room', 'candidate'), true)
  const ws = f.sockets[0]
  assert.equal(ws.url, 'ws://localhost:8080/api/v1/interviews/sessions/room/signal')
  assert.deepEqual(ws.protocols, ['niyogayna-call', 'ticket.single-use-2'])
  assert.equal(f.requests[1].init.method, 'POST')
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
  await [...f.timers.values()][0]()
  assert.deepEqual(f.sockets[1].protocols, ['niyogayna-call', 'ticket.single-use-3'])
  call.disconnect()
})

test('expired authentication stops reconnecting and releases capture', async () => {
  const f = fixture()
  const original = f.options.api
  f.options.api = async (path, init) => {
    if (path.endsWith('/signal-ticket')) throw Object.assign(new Error('Please sign in'), { status: 401 })
    return original(path, init)
  }
  const call = useInterviewCall(f.options)
  assert.equal(await call.connect('room', 'candidate'), false)
  assert.equal(f.sockets.length, 0)
  assert.equal(f.timers.size, 0)
  assert.ok(f.tracks.every((track) => track.stopped))
})

test('leaving while call authentication is pending does not reopen signaling', async () => {
  const f = fixture()
  let finish
  f.options.api = async (path) => path.endsWith('/signal-ticket') ? new Promise((resolve) => { finish = resolve }) : { iceServers: [] }
  const call = useInterviewCall(f.options)
  const pending = call.connect('room', 'candidate')
  await flush()
  call.disconnect()
  finish({ ticket: 'abandoned' })
  assert.equal(await pending, false)
  assert.equal(f.sockets.length, 0)
  assert.ok(f.tracks.every((track) => track.stopped))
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
