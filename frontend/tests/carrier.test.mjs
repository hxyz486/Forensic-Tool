import { test } from 'node:test'
import assert from 'node:assert/strict'
import { combineCarrier } from '../src/pages/carrier.ts'

test('short carriers preserve group order and Unicode', () => {
  for (const carrier of ['', 'a', 'test', '🍀竹', 'ab\ncd', 'a longer carrier']) {
    for (const width of [4, 8, 16]) {
      for (const groups of [0, 1, 4, 5, 10, 10001]) {
        const payload = Array.from({ length: groups }, (_, i) => String(i % 10000).padStart(width, '0')).join('')
        const result = combineCarrier(carrier, payload, width)
        assert.equal(result.replace(/\D/g, ''), payload)
        assert.equal(result.replace(/\d/g, ''), carrier)
        for (const block of result.match(/\d+/g) || []) assert.equal(block.length % width, 0)
      }
    }
  }
})
