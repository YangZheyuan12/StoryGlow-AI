import assert from 'node:assert/strict'
import test from 'node:test'
import { createId } from '../src/ids.js'

test('createId falls back when randomUUID is unavailable on HTTP pages', () => {
  const cryptoWithoutRandomUUID = {
    getRandomValues(bytes) {
      bytes.fill(1)
      return bytes
    },
  }

  assert.match(
    createId(cryptoWithoutRandomUUID),
    /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/,
  )
})
