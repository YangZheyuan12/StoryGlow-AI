import test from 'node:test'
import assert from 'node:assert/strict'
import { createReader, phrases } from '../src/speech.js'

function setup() {
  const spoken = []
  const states = []
  const synth = {
    speak: u => spoken.push(u),
    cancel: () => spoken.at(-1)?.onend(),
    getVoices: () => [{ lang: 'en-US' }, { lang: 'zh-CN', localService: true }],
  }
  class Utterance { constructor(text) { this.text = text } }
  const reader = createReader(synth, Utterance, (state, error) => states.push(error || state))
  return { reader, spoken, states }
}

test('reads long stories without dropping characters', () => {
  const text = '社区舞蹈。' + '我第一次参加舞蹈队😊'.repeat(100)
  assert.equal(phrases(text).join(''), text)
  assert.ok(phrases(text).every(part => part.length <= 91))
})

test('pause and resume honor word boundaries and ignore cancelled events', () => {
  const { reader, spoken, states } = setup()
  reader.start('那一年我退休了。后来开始跳舞。')
  assert.equal(spoken[0].voice.lang, 'zh-CN')
  spoken[0].onboundary({ charIndex: 3 })
  reader.pause()
  assert.equal(states.at(-1), 'paused')
  reader.resume()
  assert.equal(spoken[1].text, '我退休了。')
  spoken[0].onerror()
  spoken[1].onend()
  assert.equal(spoken[2].text, '后来开始跳舞。')
  spoken[2].onend()
  assert.equal(states.at(-1), 'idle')
})

test('stop cancels the entire queue, speech errors allow another try', () => {
  const { reader, spoken, states } = setup()
  reader.start('标题\n正文')
  reader.stop()
  spoken[0].onend()
  assert.equal(spoken.length, 1)
  reader.start('正文')
  spoken[1].onerror()
  assert.match(states.at(-1), /中文语音/)
  reader.start('再试')
  assert.equal(spoken.at(-1).text, '再试')
})
