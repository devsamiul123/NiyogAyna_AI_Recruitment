export const faceConfig = {
  backend: 'webgl', debug: false, modelBasePath: '/models/identity/', cacheModels: false,
  cacheSensitivity: 0, skipAllowed: false, warmup: 'none',
  filter: { enabled: false }, gesture: { enabled: false },
  face: {
    enabled: true,
    detector: { enabled: true, modelPath: 'blazeface.json', maxDetected: 2, minConfidence: 0.7, return: false },
    description: { enabled: false },
    mobilefacenet: { enabled: true, modelPath: 'mobileface.json', skipFrames: 0, skipTime: 0 },
    mesh: { enabled: false }, attention: { enabled: false }, iris: { enabled: false },
    emotion: { enabled: false }, gear: { enabled: false }, antispoof: { enabled: false }, liveness: { enabled: false }
  },
  body: { enabled: false }, hand: { enabled: false }, object: { enabled: false }, segmentation: { enabled: false }
}

export function faceObservation(result) {
  if (result.error) return { reason: 'model_unavailable' }
  if (!result.face?.length) return { reason: 'no_face' }
  if (result.face.length !== 1) return { reason: 'multiple_faces' }
  const face = result.face[0]
  if (face.boxScore < 0.7) return { reason: 'no_face' }
  if (face.embedding?.length !== 256 || face.embedding.some((value) => !Number.isFinite(value))) return { reason: 'model_unavailable' }
  return { descriptor: [...face.embedding], model: 'mobileface-256-v1' }
}

export function createFaceDetector(loader = () => import('@vladmandic/human')) {
  let human, preparing, generation = 0, active = 0
  const released = new WeakSet()
  function release(model) {
    if (!model || released.has(model)) return
    released.add(model)
    for (const value of Object.values(model.models?.models || {})) value?.dispose?.()
    model.models?.reset?.()
    model.reset()
  }
  return {
    async detect(video) {
      const detectingGeneration = generation
      if (!video?.srcObject?.getVideoTracks().some((track) => track.enabled && track.readyState !== 'ended') || !video.videoWidth) return { reason: 'camera_off' }
      if (!human) {
        if (!preparing) {
          const current = generation
          preparing = loader().then(async ({ Human }) => {
            const model = new Human(faceConfig)
            try {
              await model.load()
              if (current !== generation) { release(model); return }
              human = model
            } catch (error) { release(model); if (current === generation) preparing = null; throw error }
          })
        }
        await preparing
      }
      const model = human
      if (!model || detectingGeneration !== generation) return { reason: 'model_unavailable' }
      active++
      try { return faceObservation(await model.detect(video)) }
      finally {
        active--
        model.result = { face: [], body: [], hand: [], gesture: [], object: [], performance: {}, error: null }
        if (detectingGeneration !== generation) release(model)
      }
    },
    dispose() { generation++; if (!active) release(human); human = null; preparing = null }
  }
}
