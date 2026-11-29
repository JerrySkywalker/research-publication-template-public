import Mathlib.Tactic.Ring

namespace EvenNotes.Algebra

def square (n : Nat) : Nat := n * n

theorem expand (n : Nat) : square (n + 1) = square n + 2 * n + 1 := by
  unfold square
  ring

theorem atZero : square 0 = 0 := rfl

end EvenNotes.Algebra
