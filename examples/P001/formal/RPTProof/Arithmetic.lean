import Init

namespace RPTProof

def twice (n : Nat) : Nat := n + n

theorem twice_succ (n : Nat) : twice (n + 1) = twice n + 2 :=
  congrArg Nat.succ (Nat.succ_add n n)

end RPTProof
