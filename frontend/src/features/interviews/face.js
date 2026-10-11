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
  let human, preparing, HumanClass, generation = 0, active = 0
  const released = new WeakSet()
  function release(model) {
    if (!model || released.has(model)) return
    released.add(model)
    for (const value of Object.values(model.models?.models || {})) value?.dispose?.()
    model.models?.reset?.()
    model.reset()
  }
  async function prepare(backend, current) {
    const model = new HumanClass({ ...faceConfig, backend })
    try {
      await model.init?.()
      await model.load()
      if (model.models?.models && (!model.models.models.blazeface || !model.models.models.mobilefacenet)) throw new Error('Face models did not load')
      if (current !== generation) { release(model); return null }
      return model
    } catch (error) { release(model); throw error }
  }
  return {
    async detect(video) {
      const detectingGeneration = generation
      if (!video?.srcObject?.getVideoTracks().some((track) => track.enabled && track.readyState !== 'ended') || !video.videoWidth) return { reason: 'camera_off' }
      if (!human) {
        if (!preparing) {
          const current = generation
          preparing = loader().then(async ({ Human }) => {
            HumanClass = Human
            try {
              let prepared
              try { prepared = await prepare('webgl', current) }
              catch { prepared = await prepare('cpu', current) }
              if (current === generation) human = prepared
              else release(prepared)
            } catch (error) { if (current === generation) preparing = null; throw error }
          })
        }
        await preparing
      }
      let model = human
      if (!model || detectingGeneration !== generation) return { reason: 'model_unavailable' }
      active++
      try {
        let result
        try {
          result = await model.detect(video)
          if (result.error) throw new Error('Face inference failed')
        } catch (error) {
          if (model.config?.backend === 'cpu' || detectingGeneration !== generation) throw error
          release(model)
          model = await prepare('cpu', detectingGeneration)
          if (!model) return { reason: 'model_unavailable' }
          human = model
          result = await model.detect(video)
        }
        return faceObservation(result)
      }
      finally {
        active--
        if (model) model.result = { face: [], body: [], hand: [], gesture: [], object: [], performance: {}, error: null }
        if (detectingGeneration !== generation) release(model)
      }
    },
    dispose() { generation++; if (!active) release(human); human = null; preparing = null }
  }
}
