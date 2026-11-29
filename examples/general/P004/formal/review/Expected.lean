import Init

namespace ReviewedGrid

def twice : Nat → Nat := fun n => Nat.add n n

def stepStatement : Prop :=
  ∀ n : Nat, twice (Nat.succ n) = Nat.succ (Nat.succ (twice n))

end ReviewedGrid
