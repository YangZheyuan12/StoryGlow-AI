import assert from 'node:assert/strict'
import test from 'node:test'
import { createMockConversation, getMockConversation, interactMock } from '../src/mock.js'

function start(profile) {
  let state = createMockConversation(profile)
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

test('the mock follows the public backend contract through draft generation', () => {
  const chat = start()
  const question = chat.answer('退休后我开始跳舞')
  assert.equal(question.ui_state, 'question')
  assert.equal(typeof question.question.text, 'string')

  const review = chat.answer('第一次我站在最后一排，跟不上。后来终于能跳完整支舞了，特别有成就感。')
  assert.equal(review.ui_state, 'review')
  assert.equal(review.draft, null)
  assert.equal(review.story_card.feeling, '特别有成就感')

  const edited = { ...review.story_card, action: '我站在靠窗的一排' }
  const saved = chat.command('edit_story_card', { story_card: edited })
  assert.equal(saved.story_card.action, '我站在靠窗的一排')

  const confirmed = chat.command('confirm_story_card')
  assert.equal(confirmed.ui_state, 'draft')
  assert.equal(confirmed.draft, null)
  assert.deepEqual(confirmed.actions.map(action => action.type), ['generate_draft'])

  const generated = chat.command('generate_draft')
  assert.match(generated.draft.content, /我站在靠窗的一排/)
  assert.equal(generated.draft.verification.status, 'passed')
})

test('a concrete event and feeling can go directly to review', () => {
  const response = start().answer('第一次去跳舞我站在最后一排，心里很紧张。')
  assert.equal(response.ui_state, 'review')
  assert.equal(response.story_card.title, '第一次去跳舞我站在最后一排')
})

test('organize requires an event and then creates a canonical story card', () => {
  const chat = start()
  assert.throws(() => chat.command('organize'), { status: 409 })
  chat.answer('退休后开始跳舞')
  const review = chat.command('organize')
  assert.equal(review.ui_state, 'review')
  assert.ok(review.story_card.title)
  assert.deepEqual(review.actions.map(action => action.type), ['edit_story_card', 'confirm_story_card'])
})

test('finishing a generated draft reaches the complete state', () => {
  const chat = start({ hobbies: ['跳舞'] })
  assert.match(chat.current().question.text, /跳舞/)
  chat.answer('第一次参加社区舞蹈班，我很紧张。')
  chat.command('confirm_story_card')
  chat.command('generate_draft')
  const completed = chat.command('finish')
  assert.equal(completed.ui_state, 'complete')
  assert.deepEqual(completed.actions.map(action => action.type), ['restart'])
})

test('profile, server messages, and skip match the integrated backend contract', () => {
  const chat = start({ ageRange: '60–69 岁', gender: '女', hobbies: ['跳舞'] })
  assert.match(chat.current().question.text, /跳舞/)
  assert.deepEqual(chat.current().actions.map(action => action.type), [
    'submit', 'skip', 'organize',
  ])

  const skipped = chat.command('skip')
  assert.notEqual(skipped.question.slot, 'event')
  assert.deepEqual(skipped.messages.slice(0, 2).map(message => message.role), [
    'guide', 'user',
  ])
})

test('repeated skips stop after the backend follow-up limit', () => {
  const chat = start()
  let state = chat.command('skip')
  while (state.ui_state === 'question') state = chat.command('skip')

  assert.equal(state.ui_state, 'review')
  assert.equal(state.story_card.event, '（待补充具体经历）')
})
