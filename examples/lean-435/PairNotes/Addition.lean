import Mathlib.Tactic.Ring

namespace PairNotes

def increment (n : ℤ) : ℤ := n + 1

theorem commuteIncremented (a b : ℤ) : increment a + b = b + (a + 1) := by
  unfold increment
  ring

end PairNotes
