import Init

namespace ReviewedPolynomial

def square : Nat → Nat := fun n => Nat.mul n n

def expandStatement : Prop :=
  ∀ n : Nat, square (Nat.succ n) = square n + 2 * n + 1

def zeroStatement : Prop := square 0 = 0

end ReviewedPolynomial
