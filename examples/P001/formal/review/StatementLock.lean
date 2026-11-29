/-
Adapted from the MIT-licensed Research Design Lab Template StatementLock.
Copyright (c) 2026 JerrySkywalker. See docs/ATTRIBUTION.md and LICENSE.
-/

import RPTProof
import Lean

open Lean Elab Command Meta

namespace StatementLock

def expectedTwice : Nat → Nat :=
  fun n => Nat.add n n

def expectedStatement : Prop :=
  ∀ n : Nat, expectedTwice (Nat.succ n) = Nat.succ (Nat.succ (expectedTwice n))

run_cmd liftTermElabM do
  let env ← getEnv
  let modules := [`RPTProof, `RPTProof.Arithmetic]
  let platform := [`Init, `Lean, `Std]
  for name in modules do
    unless env.header.moduleNames.contains name do
      throwError "missing accepted module {name}"
  for name in env.header.moduleNames do
    unless modules.contains name || platform.contains name.getRoot do
      throwError "unexpected module in accepted import graph: {name}"

  let theoremName := `RPTProof.twice_succ
  let definitionName := `RPTProof.twice
  let some (.thmInfo theoremInfo) := env.find? theoremName
    | throwError "missing accepted theorem {theoremName}"
  let some (.defnInfo definitionInfo) := env.find? definitionName
    | throwError "missing material definition {definitionName}"
  let some (.defnInfo lockedDefinition) := env.find? `StatementLock.expectedTwice
    | throwError "missing independently locked definition"
  let some (.defnInfo lockedStatement) := env.find? `StatementLock.expectedStatement
    | throwError "missing independently locked statement"
  unless ← withTransparency .all (isDefEq definitionInfo.value lockedDefinition.value) do
    throwError "locked definition changed"
  unless ← withTransparency .all (isDefEq theoremInfo.type lockedStatement.value) do
    throwError "locked statement changed"

  let exported := env.constants.toList.filterMap fun (name, _) =>
    match env.getModuleIdxFor? name with
    | some idx =>
      if modules.contains env.header.moduleNames[idx.toNat]! then some name else none
    | none => none
  unless exported.contains definitionName && exported.contains theoremName do
    throwError "incomplete accepted declaration inventory"
  for name in exported do
    let axioms ← Lean.collectAxioms name
    unless axioms.isEmpty do
      throwError "unapproved transitive axioms in {name}: {axioms.toList}"
    logInfo m!"{name} axioms: {axioms.toList}"
  logInfo m!"RPT-LOCK PASS {theoremName}"

end StatementLock
