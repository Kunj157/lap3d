import { describe, expect, it } from 'vitest'
import { centimetres, metres, partName, seconds, signedSeconds } from './format'

describe('seconds', () => {
  it('shows three decimals', () => {
    expect(seconds(4.1542)).toBe('4.154 s')
  })
})

describe('centimetres', () => {
  it('shows whole centimetres', () => {
    expect(centimetres(0.0421)).toBe('4 cm')
  })
})

describe('signedSeconds', () => {
  it('shows a plus for slower and a minus for faster', () => {
    expect(signedSeconds(0.0312)).toBe('+0.031 s')
    expect(signedSeconds(-0.0312)).toBe('\u22120.031 s')
  })

  it('has no sign at zero', () => {
    expect(signedSeconds(0)).toBe('0.000 s')
    expect(signedSeconds(-0.0002)).toBe('0.000 s')
    expect(signedSeconds(-0.004, 2)).toBe('0.00 s')
  })
})

describe('partName', () => {
  it('names the seven parts and closes the lap at gate 1', () => {
    const names = [1, 2, 3, 4, 5, 6, 7].map(partName)
    expect(names).toEqual(['1-2', '2-3', '3-4', '4-5', '5-6', '6-7', '7-1'])
  })
})

describe('metres', () => {
  it('shows one decimal', () => {
    expect(metres(51.04)).toBe('51.0 m')
  })
})
