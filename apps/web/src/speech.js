// Keep long stories in short phrases, without cutting surrogate pairs.
export function phrases(text) {
  const result = []
  let part = ''
  for (const char of text) {
    part += char
    if (/[。！？!?；;\n]/u.test(char) || part.length >= 90 ||
        (part.length >= 30 && /[，、,：]/u.test(char))) {
      if (part.trim()) result.push(part.trim())
      part = ''
    }
  }
  if (part.trim()) result.push(part.trim())
  return result
}

export function createReader(synth, Utterance, update) {
  let queue = []
  let current = null
  let offset = 0
  let index = 0

  function stop(message = '') {
    const speaking = current
    current = null
    queue = []
    index = offset = 0
    if (speaking) synth.cancel()
    update('idle', message)
  }

  function speak() {
    try {
      const phrase = queue[index]
      const start = offset
      const utterance = new Utterance(phrase.slice(start))
      current = utterance
      const voices = synth.getVoices()
      const chinese = voices.filter(v => /^(zh|cmn)([-_]|$)/i.test(v.lang))
      const voice = chinese.find(v => v.localService && /CN/i.test(v.lang))
        || chinese.find(v => /CN/i.test(v.lang)) || chinese.find(v => v.localService)
        || chinese[0]
      if (voice) utterance.voice = voice
      utterance.lang = voice?.lang || 'zh-CN'
      utterance.rate = 0.9
      utterance.onboundary = event => {
        if (current === utterance && event.charIndex >= 0 && start + event.charIndex < phrase.length)
          offset = start + event.charIndex
      }
      utterance.onend = () => {
        if (current !== utterance) return
        current = null
        offset = 0
        if (++index < queue.length) speak()
        else stop()
      }
      utterance.onerror = () => {
        if (current === utterance) stop('暂时读不出来，请检查设备的中文语音设置，或换个浏览器试试。')
      }
      update('reading', '')
      synth.speak(utterance)
    } catch {
      stop('朗读暂时用不了，请稍后再试。')
    }
  }

  return {
    start(text) {
      stop()
      queue = phrases(text)
      if (queue.length) speak()
    },
    pause() {
      if (!current) return
      // Some mobile engines stop completely on pause. Resume from the last
      // reported boundary, or the start of this phrase if none was supplied.
      current = null
      synth.cancel()
      update('paused', '')
    },
    resume() {
      if (!current && queue.length) speak()
    },
    stop,
  }
}
