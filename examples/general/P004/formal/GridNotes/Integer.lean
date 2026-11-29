import Init

namespace GridNotes.Core

def twice (n : Nat) : Nat := n + n

theorem step (n : Nat) : twice (n + 1) = twice n + 2 :=
  congrArg Nat.succ (Nat.succ_add n n)

end GridNotes.Core
