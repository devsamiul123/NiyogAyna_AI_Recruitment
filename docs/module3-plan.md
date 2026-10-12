# Module 3 implementation plan

Implement and commit each feature in WBS order on the active branch. Local .env and QA artifacts remain ignored.

1. 3.1 Interview sessions (F3): private candidate/job sessions, explicit participant accounts, join/start/end persistence and participant pages. Verify ownership, candidate privacy, lifecycle transitions and migration compatibility.
2. 3.2 Video and audio call (F3): authenticated two-party WebRTC signaling, microphone/camera controls, device feedback and reconnect. Verify signaling isolation, peer lifecycle and media cleanup.
3. 3.3 Live transcript (F4): consented microphone capture on each participant channel, local speech recognition, timestamped durable segments and reopening. Verify persistence, role attribution, idempotency, silence/errors and cancellation/deletion.
4. 3.4 Candidate identity and profile [Optional] (F7): explicit biometric consent/reference enrollment, local face descriptors, bounded similarity/unknown results and interviewer-only matched profile. Verify consent, data isolation, withdrawal and safe profile disclosure.

Browser camera/microphone and real multi-device quality require live verification. Record these separately from automated checks; do not label an unavailable check passed.
