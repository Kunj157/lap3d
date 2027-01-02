export function seconds(value: number, digits = 3): string {
  return `${value.toFixed(digits)} s`
}

/** A time difference. Positive is slower. Zero has no sign. */
export function signedSeconds(value: number, digits = 3): string {
  if (Math.abs(value) < 0.5 / 10 ** digits) return `${(0).toFixed(digits)} s`
  return `${value > 0 ? '+' : '\u2212'}${Math.abs(value).toFixed(digits)} s`
}

/** Part k runs from gate k to the next gate. Part 7 ends at gate 1. */
export function partName(part: number): string {
  return `${part}-${(part % 7) + 1}`
}

/** A distance in metres, shown in cm. */
export function centimetres(value: number): string {
  return `${(value * 100).toFixed(0)} cm`
}

export function metres(value: number): string {
  return `${value.toFixed(1)} m`
}
