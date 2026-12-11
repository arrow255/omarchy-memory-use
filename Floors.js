.pragma library

// The floors a person steps through, in MiB: round numbers whose steps grow
// with the size, from 50 MB to whatever the machine has (2 TB or 2 PB alike).
// Under 1 GB: 50 75 100 150 200 250 300 400 500 600 750. From there, three
// per doubling: 1 1.25 1.5 2 2.5 3 4 5 6 8 10 12 16 ... GB, then TB the same way.

var MIN_MB = 50
var SMALL = [50, 75, 100, 150, 200, 250, 300, 400, 500, 600, 750]

// Every step up to and including the first one at or over maxMb.
function ladder(maxMb) {
  var top = Math.max(1024, Number(maxMb) || 0)
  var steps = SMALL.slice()
  for (var base = 1024; ; base *= 2) {
    var tier = [base, base * 1.25, base * 1.5]
    for (var i = 0; i < tier.length; i++) {
      steps.push(tier[i])
      if (tier[i] >= top) return steps
    }
    if (base > 1e12) return steps  // a guard: nothing has this much memory
  }
}

// The next step from current, `times` the way: 1 for a click, 2 with Shift,
// 10 with Ctrl, 100 with both. A factor jumps to the step nearest
// current * factor (or / factor), and always moves at least one step.
// Off is 0: a step down from the lowest floor turns the list off, and a step
// up from off brings it back at the lowest. `repeating` (a held button) stops
// at the lowest instead of turning the list off on its own.
function step(current, direction, factor, maxMb, repeating) {
  var steps = ladder(maxMb)
  if (Number(current) === 0) return direction > 0 ? MIN_MB : 0
  if (direction < 0 && Number(current) <= MIN_MB) return repeating ? MIN_MB : 0
  var cur = Number(current) || 300
  var i = nearest(steps, cur)
  var target = factor > 1 ? (direction > 0 ? cur * factor : cur / factor) : -1
  var j
  if (target < 0) {
    j = direction > 0 ? (steps[i] > cur ? i : i + 1) : (steps[i] < cur ? i : i - 1)
  } else {
    j = nearest(steps, target)
    if (direction > 0 && steps[j] <= cur) j = i + 1
    if (direction < 0 && steps[j] >= cur) j = i - 1
  }
  return steps[Math.max(0, Math.min(steps.length - 1, j))]
}

// How far a modifier set jumps.
function factor(shift, ctrl) {
  return shift && ctrl ? 100 : ctrl ? 10 : shift ? 2 : 1
}

function nearest(steps, value) {
  var best = 0
  for (var i = 1; i < steps.length; i++)
    if (Math.abs(Math.log(steps[i] / value)) < Math.abs(Math.log(steps[best] / value))) best = i
  return best
}

// A floor in its own unit and as few decimals as it needs: [value, "mb"|"gb"|"tb"].
function unitOf(mb) {
  if (mb >= 1024 * 1024) return [mb / (1024 * 1024), "tb"]
  if (mb >= 1024) return [mb / 1024, "gb"]
  return [mb, "mb"]
}

function decimals(value) {
  return Math.abs(value - Math.round(value)) < 1e-9 ? 0
    : Math.abs(value * 10 - Math.round(value * 10)) < 1e-9 ? 1 : 2
}
