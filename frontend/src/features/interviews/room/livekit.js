import { Room, RoomEvent, Track } from 'livekit-client'

export async function joinLiveKit(credentials, stream, role, update, sdk = { Room, RoomEvent, Track }) {
  const { Room: RoomClass, RoomEvent, Track } = sdk
  const room = new RoomClass({ adaptiveStream: true, dynacast: true })
  const expected = role === 'interviewer' ? ':candidate' : ':interviewer'
  function refresh() {
    const tracks = []
    for (const participant of room.remoteParticipants.values()) {
      if (!participant.identity.endsWith(expected)) continue
      for (const publication of participant.trackPublications.values()) {
        if (publication.track?.mediaStreamTrack) tracks.push(publication.track.mediaStreamTrack)
      }
    }
    const present = [...room.remoteParticipants.values()].some(p => p.identity.endsWith(expected))
    update({ remote: tracks.length ? new MediaStream(tracks) : null, state: present ? 'connected' : 'waiting for participant', connected: present })
  }
  for (const event of [RoomEvent.TrackSubscribed, RoomEvent.TrackUnsubscribed, RoomEvent.ParticipantConnected, RoomEvent.ParticipantDisconnected]) room.on(event, refresh)
  room.on(RoomEvent.Reconnecting, () => update({ state: 'reconnecting', connected: false }))
  room.on(RoomEvent.Reconnected, refresh)
  room.on(RoomEvent.Disconnected, () => update({ remote: null, state: 'disconnected', connected: false, error: 'Call disconnected. Reconnect if the interview is still active.' }))
  try {
    await room.connect(credentials.url, credentials.token)
    for (const track of stream.getTracks()) await room.localParticipant.publishTrack(track, { source: track.kind === 'audio' ? Track.Source.Microphone : Track.Source.Camera })
    await room.startAudio()
    refresh()
    return room
  } catch {
    await room.disconnect()
    throw new Error('LiveKit could not connect. Check the project settings, network and quota, then reconnect.')
  }
}
