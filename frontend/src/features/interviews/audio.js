export function pcmWav(samples, sampleRate = 16000) {
  const length = Math.round(samples.length * 16000 / sampleRate)
  const buffer = new ArrayBuffer(44 + length * 2)
  const view = new DataView(buffer)
  const text = (offset, value) => { for (let i = 0; i < value.length; i++) view.setUint8(offset + i, value.charCodeAt(i)) }
  text(0, 'RIFF'); view.setUint32(4, 36 + length * 2, true); text(8, 'WAVE'); text(12, 'fmt ')
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true)
  view.setUint32(24, 16000, true); view.setUint32(28, 32000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true)
  text(36, 'data'); view.setUint32(40, length * 2, true)
  for (let i = 0; i < length; i++) {
    const start = Math.floor(i * sampleRate / 16000), end = Math.max(start + 1, Math.floor((i + 1) * sampleRate / 16000))
    let value = 0
    for (let index = start; index < Math.min(end, samples.length); index++) value += samples[index]
    value = Math.max(-1, Math.min(1, value / (end - start)))
    view.setInt16(44 + i * 2, value < 0 ? value * 32768 : value * 32767, true)
  }
  return new Blob([buffer], { type: 'audio/wav' })
}

export function audioQueue(indexedDB = globalThis.indexedDB) {
  let database
  async function open() {
    if (!indexedDB) throw new Error('This browser cannot retain unsent audio. Use a browser with IndexedDB enabled.')
    if (database) return database
    database = await new Promise((resolve, reject) => {
      const request = indexedDB.open('niyogayna-interview-audio', 1)
      request.onupgradeneeded = () => request.result.createObjectStore('chunks', { keyPath: 'client_id' })
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => reject(new Error('Unsent audio storage is unavailable'))
    })
    return database
  }
  async function operation(mode, fn) {
    const db = await open()
    return new Promise((resolve, reject) => {
      const transaction = db.transaction('chunks', mode)
      const request = fn(transaction.objectStore('chunks'))
      let result
      request.onsuccess = () => { result = request.result }
      transaction.oncomplete = () => resolve(result)
      transaction.onerror = () => reject(new Error('Could not store or read unsent interview audio'))
    })
  }
  return {
    put: (value) => operation('readwrite', (store) => store.put(value)),
    remove: (id) => operation('readwrite', (store) => store.delete(id)),
    list: async (id, role) => (await operation('readonly', (store) => store.getAll())).filter((row) => row.session_id === id && row.role === role).sort((a, b) => a.offset_ms - b.offset_ms),
    close: () => { database?.close(); database = null },
  }
}
