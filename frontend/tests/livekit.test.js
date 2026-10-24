import assert from 'node:assert/strict'
import test from 'node:test'
import { joinLiveKit } from '../src/features/interviews/room/livekit.js'

test('LiveKit publishes isolated microphone/camera tracks and updates remote media and reconnect state', async () => {
  const old = globalThis.MediaStream
  globalThis.MediaStream = class { constructor(tracks) { this.tracks = tracks } }
  const updates = [], published = [], local = [{ kind: 'audio' }, { kind: 'video' }]
  const events = Object.fromEntries(['TrackSubscribed', 'TrackUnsubscribed', 'ParticipantConnected', 'ParticipantDisconnected', 'Reconnecting', 'Reconnected', 'Disconnected'].map(v => [v, v]))
  class Room {
    remoteParticipants = new Map()
    listeners = {}
    localParticipant = { publishTrack: async (...args) => published.push(args) }
    on(event, fn) { this.listeners[event] = fn; return this }
    async connect(url, token) { assert.equal(url, 'wss://example.invalid'); assert.equal(token, 'scoped-token') }
    async startAudio() {}
    async disconnect() { this.listeners.Disconnected() }
  }
  try {
    const room = await joinLiveKit({ url: 'wss://example.invalid', token: 'scoped-token' }, { getTracks: () => local }, 'interviewer', u => updates.push(u), { Room, RoomEvent: events, Track: { Source: { Microphone: 'mic', Camera: 'cam' } } })
    assert.deepEqual(published.map(row => row[1].source), ['mic', 'cam'])
    assert.equal(updates.at(-1).connected, false)
    const audio = { kind: 'audio' }
    room.remoteParticipants.set('candidate', { identity: 'opaque:candidate', trackPublications: new Map([['a', { track: { mediaStreamTrack: audio } }]]) })
    room.listeners.TrackSubscribed()
    assert.equal(updates.at(-1).connected, true)
    assert.deepEqual(updates.at(-1).remote.tracks, [audio])
    room.listeners.Reconnecting()
    assert.equal(updates.at(-1).connected, false)
    room.listeners.Reconnected()
    assert.equal(updates.at(-1).connected, true)
    room.remoteParticipants.clear()
    room.listeners.ParticipantDisconnected()
    assert.equal(updates.at(-1).remote, null)
    await room.disconnect()
    assert.equal(updates.at(-1).state, 'disconnected')
  } finally { globalThis.MediaStream = old }
})

test('failed LiveKit connection closes the room and does not expose SDK error content', async () => {
  let closed = false
  class Room {
    on() { return this }
    async connect() { throw Error('PRIVATE TOKEN') }
    async disconnect() { closed = true }
  }
  await assert.rejects(joinLiveKit({}, {}, 'candidate', () => {}, { Room, RoomEvent: {}, Track: {} }), error => !error.message.includes('PRIVATE') && error.message.includes('LiveKit'))
  assert(closed)
})
