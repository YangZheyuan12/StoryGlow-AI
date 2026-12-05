import assert from 'node:assert/strict'
import test from 'node:test'
import { createMockConversation, getMockConversation, interactMock } from '../src/mock.js'

function start() {
  let state = createMockConversation()
  function send(input) {
    state = interactMock(state.conversation_id, {
      request_id: crypto.randomUUID(), version: state.version, ...input,
    })
    return state
  }
  return {
    answer: content => send({ input_type: 'text', content }),
    command: (command, payload) => send({ input_type: 'command', command, payload }),
    current: () => getMockConversation(state.conversation_id),
  }
}

test('the dance story can be read during questions, edited, and confirmed before drafting', () => {
  const chat = start()
  const question = chat.answer('退休后我开始跳舞')
  assert.equal(question.ui_state, 'question')
  assert.equal(chat.current().story_card.event, '退休后我开始跳舞')
  const review = chat.answer('第一次我站在最后一排，跟不上。后来终于能跳完整支舞了，特别有成就感。')
  assert.equal(review.ui_state, 'review')
  assert.equal(review.draft, null)
  const saved = chat.command('edit_card', { story_card: { ...review.story_card, details: ['我站在靠窗的一排'] } })
  assert.equal(saved.ui_state, 'review')
  const draft = chat.command('confirm_card')
  assert.match(draft.draft, /我站在靠窗的一排/)
  assert.doesNotMatch(draft.draft, /最后一排/)
})

test('a concrete event and feeling can go directly to review', () => {
  assert.equal(start().answer('第一次去跳舞我站在最后一排，心里很紧张。').ui_state, 'review')
})

test('organize stops questions when an event exists and asks for an event otherwise', () => {
  const chat = start()
  assert.throws(() => chat.command('organize'), { status: 400 })
  chat.answer('退休后开始跳舞')
  assert.equal(chat.command('organize').ui_state, 'review')
})

test('three follow-up questions are distinct and the next skip enters review', () => {
  const chat = start()
  const replies = [chat.answer('退休后开始跳舞'), chat.command('skip'), chat.command('skip')]
  assert.ok(replies.every(reply => reply.ui_state === 'question'))
  assert.equal(new Set(replies.map(reply => reply.question)).size, 3)
  assert.equal(chat.command('skip').ui_state, 'review')
})
