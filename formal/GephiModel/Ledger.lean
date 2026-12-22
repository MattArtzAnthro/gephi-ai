/-
  mcp-server/session_ledger.py: the methods record.

  An entry is modelled by what the summary reads from it: its kind and, for a visual mapping,
  its channel. `legend_one_per_channel` proves a legend never describes one channel twice;
  `new_graph_is_empty` proves a change of graph starts an empty record. Twenty earlier ones are
  kept, and beyond them every one that records a shared file: `shared_record_kept` proves such a
  record is never dropped, `earlier_bounded` that nothing else goes past twenty, and
  `new_graph_keeps_record` when the record just ended is kept. `forget_removes` proves a reset
  channel leaves the legend.
-/
namespace GephiModel

inductive Channel | nodeColour | nodeSize | edgeColour | edgeWidth
  deriving DecidableEq, Repr

inductive Entry
  | mapping (ch : Channel) (tag : Nat)   -- tag stands for the column and palette
  | layout (tag : Nat) (stopped : Bool)
  | statistic (tag : Nat)
  | analysis (tag : Nat)
  | shared (tag : Nat)                   -- a file that left the project (a web map)
  deriving DecidableEq, Repr

def Entry.channel? : Entry → Option Channel
  | .mapping ch _ => some ch
  | _ => none

/-- Python's dict keyed by channel: a later mapping replaces the value and keeps the place. -/
def put (items : List (Channel × Nat)) (ch : Channel) (tag : Nat) : List (Channel × Nat) :=
  match items with
  | [] => [(ch, tag)]
  | (c, t) :: rest => if c = ch then (c, tag) :: rest else (c, t) :: put rest ch tag

def legendFrom (acc : List (Channel × Nat)) : List Entry → List (Channel × Nat)
  | [] => acc
  | .mapping ch tag :: rest => legendFrom (put acc ch tag) rest
  | _ :: rest => legendFrom acc rest

def legendItems (entries : List Entry) : List (Channel × Nat) := legendFrom [] entries

def earlierKept : Nat := 20

structure Ledger where
  entries : List Entry
  earlier : List (List Entry)

def isShared (entries : List Entry) : Bool :=
  entries.any fun e => match e with
    | .shared _ => true
    | _ => false

/-- Drop the first `n` that do not satisfy `keep`; everything that does stays, in order. -/
def trimPast {α : Type} (keep : α → Bool) : Nat → List α → List α
  | 0, l => l
  | _ + 1, [] => []
  | n + 1, a :: rest => if keep a then a :: trimPast keep (n + 1) rest else trimPast keep n rest

def Ledger.startNewGraph (l : Ledger) : Ledger :=
  if l.entries.isEmpty then { l with entries := [] }
  else
    let e := l.earlier ++ [l.entries]
    { entries := [], earlier := trimPast isShared (e.length - earlierKept) e }

def Ledger.forgetChannel (l : Ledger) (ch : Channel) : Ledger :=
  { l with entries := l.entries.filter (fun e => e.channel? != some ch) }

theorem put_keys (items : List (Channel × Nat)) (ch : Channel) (tag : Nat) :
    (put items ch tag).map Prod.fst =
      if ch ∈ items.map Prod.fst then items.map Prod.fst else items.map Prod.fst ++ [ch] := by
  induction items with
  | nil => simp [put]
  | cons hd tl ih =>
    obtain ⟨c, t⟩ := hd
    by_cases hc : c = ch
    · simp [put, hc]
    · have hne : ¬ ch = c := fun h => hc h.symm
      simp only [put, hc, ite_false, List.map_cons, ih, List.mem_cons, hne, false_or]
      split <;> simp

theorem put_nodup (items : List (Channel × Nat)) (ch : Channel) (tag : Nat)
    (h : (items.map Prod.fst).Nodup) : ((put items ch tag).map Prod.fst).Nodup := by
  rw [put_keys]
  split
  · exact h
  · rename_i hn
    rw [List.nodup_append]
    refine ⟨h, by simp, ?_⟩
    intro a ha b hb
    simp only [List.mem_singleton] at hb
    subst hb
    intro hab
    subst hab
    exact hn ha

theorem legendFrom_nodup (acc : List (Channel × Nat)) (entries : List Entry)
    (h : (acc.map Prod.fst).Nodup) : ((legendFrom acc entries).map Prod.fst).Nodup := by
  induction entries generalizing acc with
  | nil => exact h
  | cons e rest ih =>
    cases e with
    | mapping ch tag => exact ih _ (put_nodup acc ch tag h)
    | layout _ _ => exact ih _ h
    | statistic _ => exact ih _ h
    | analysis _ => exact ih _ h
    | shared _ => exact ih _ h

/-- A legend holds at most one item per visual channel. -/
theorem legend_one_per_channel (entries : List Entry) :
    ((legendItems entries).map Prod.fst).Nodup :=
  legendFrom_nodup [] entries (by simp)

theorem new_graph_is_empty (l : Ledger) : l.startNewGraph.entries = [] := by
  unfold Ledger.startNewGraph
  split <;> rfl

theorem trim_keeps {α : Type} (keep : α → Bool) (n : Nat) (l : List α) (a : α)
    (h : a ∈ l) (hk : keep a = true) : a ∈ trimPast keep n l := by
  induction l generalizing n with
  | nil => simp at h
  | cons b rest ih =>
    cases n with
    | zero => exact h
    | succ n =>
      simp only [trimPast]
      rcases List.mem_cons.mp h with rfl | hr
      · simp [hk]
      · split
        · exact List.mem_cons_of_mem _ (ih _ hr)
        · exact ih _ hr

theorem trim_count {α : Type} (keep : α → Bool) (n : Nat) (l : List α) :
    (trimPast keep n l).countP keep = l.countP keep := by
  induction l generalizing n with
  | nil => cases n <;> rfl
  | cons b rest ih =>
    cases n with
    | zero => rfl
    | succ n =>
      simp only [trimPast]
      split
      · rename_i hb; simp [List.countP_cons, hb, ih]
      · rename_i hb; simp [List.countP_cons, hb, ih]

theorem trim_length {α : Type} (keep : α → Bool) (n : Nat) (l : List α) :
    (trimPast keep n l).length ≤ max (l.length - n) (l.countP keep) := by
  induction l generalizing n with
  | nil => cases n <;> simp [trimPast]
  | cons b rest ih =>
    cases n with
    | zero => simp only [trimPast]; omega
    | succ n =>
      simp only [trimPast]
      split
      · rename_i hb
        have := ih (n + 1)
        have hc : rest.countP keep ≤ rest.length := List.countP_le_length
        simp only [List.length_cons, List.countP_cons, hb, ite_true]
        omega
      · rename_i hb
        have := ih n
        simp only [List.length_cons, List.countP_cons, hb]
        simp only [Bool.false_eq_true, ite_false]
        omega

theorem trim_append_last {α : Type} (keep : α → Bool) (n : Nat) (l : List α) (a : α)
    (h : keep a = true ∨ n + l.countP keep ≤ l.length) :
    trimPast keep n (l ++ [a]) = trimPast keep n l ++ [a] := by
  induction l generalizing n with
  | nil =>
    cases n with
    | zero => rfl
    | succ n =>
      rcases h with h | h
      · simp [trimPast, h]
      · simp at h
  | cons b rest ih =>
    cases n with
    | zero => rfl
    | succ n =>
      simp only [List.cons_append, trimPast]
      split
      · rename_i hb
        rw [ih]
        · rfl
        · refine h.imp id fun h => ?_
          simp only [List.length_cons, List.countP_cons, hb, ite_true] at h
          omega
      · rename_i hb
        apply ih
        refine h.imp id fun h => ?_
        simp only [List.length_cons, List.countP_cons, hb] at h
        simp only [Bool.false_eq_true, ite_false] at h
        omega

/-- Past twenty, only records of a shared file are kept, and this holds from one graph to the
    next. -/
theorem earlier_bounded (l : Ledger)
    (h : l.earlier.length ≤ max earlierKept (l.earlier.countP isShared)) :
    l.startNewGraph.earlier.length ≤
      max earlierKept (l.startNewGraph.earlier.countP isShared) := by
  unfold Ledger.startNewGraph
  split
  · exact h
  · simp only [trim_count]
    have := trim_length isShared ((l.earlier ++ [l.entries]).length - earlierKept)
      (l.earlier ++ [l.entries])
    omega

/-- A record of a shared file, earlier or just ended, is never dropped. -/
theorem shared_record_kept (l : Ledger) (r : List Entry) (h : r ∈ l.earlier ++ [l.entries])
    (hr : isShared r = true) : r ∈ l.startNewGraph.earlier := by
  unfold Ledger.startNewGraph
  split
  · rename_i he
    rcases List.mem_append.mp h with h1 | h1
    · exact h1
    · simp only [List.mem_singleton] at h1
      subst h1
      rw [List.isEmpty_iff.mp he] at hr
      simp [isShared] at hr
  · exact trim_keeps isShared _ _ r h hr

/-- A record that was not empty is kept as the newest earlier section, unless twenty records of
    shared files already fill the places and it is not one itself. -/
theorem new_graph_keeps_record (l : Ledger) (h : l.entries.isEmpty = false)
    (room : isShared l.entries = true ∨ l.earlier.countP isShared < earlierKept) :
    l.startNewGraph.earlier.getLast? = some l.entries := by
  unfold Ledger.startNewGraph
  simp only [h, Bool.false_eq_true, ite_false]
  rw [trim_append_last]
  · simp
  · refine room.imp id fun hc => ?_
    have : l.earlier.countP isShared ≤ l.earlier.length := List.countP_le_length
    simp only [List.length_append, List.length_singleton, earlierKept] at *
    omega

/-- Which of a run of records are left with room for `room`: each is given as "records a shared
    file", oldest first, and named by its place. test_formal_conformance.py holds
    session_ledger.py to the lines below. -/
def kept (room : Nat) (shared : List Bool) : List Nat :=
  (trimPast (·.1) (shared.length - room) (shared.zip (List.range shared.length))).map (·.2)

example : kept 2 [false] = [0] := by decide
example : kept 2 [false, false] = [0, 1] := by decide
example : kept 2 [false, false, false] = [1, 2] := by decide
example : kept 2 [true, false, false] = [0, 2] := by decide
example : kept 2 [false, true, false] = [1, 2] := by decide
example : kept 2 [true, true, false] = [0, 1] := by decide
example : kept 2 [true, true, true] = [0, 1, 2] := by decide
example : kept 2 [false, true, true] = [1, 2] := by decide
example : kept 1 [true, false, true] = [0, 2] := by decide
example : kept 3 [false, true, false, false, true] = [1, 3, 4] := by decide

theorem put_mem_key (items : List (Channel × Nat)) (ch : Channel) (tag : Nat) (c : Channel)
    (h : c ∈ (put items ch tag).map Prod.fst) : c = ch ∨ c ∈ items.map Prod.fst := by
  rw [put_keys] at h
  split at h
  · exact Or.inr h
  · simp only [List.mem_append, List.mem_singleton] at h
    exact h.symm

theorem legendFrom_keys (acc : List (Channel × Nat)) (entries : List Entry) (c : Channel)
    (h : c ∈ (legendFrom acc entries).map Prod.fst) :
    c ∈ acc.map Prod.fst ∨ ∃ e ∈ entries, e.channel? = some c := by
  induction entries generalizing acc with
  | nil => exact Or.inl h
  | cons e rest ih =>
    cases e with
    | mapping ch tag =>
      rcases ih _ h with h1 | ⟨e, he, hc⟩
      · rcases put_mem_key acc ch tag c h1 with h2 | h2
        · subst h2; exact Or.inr ⟨_, List.mem_cons_self, rfl⟩
        · exact Or.inl h2
      · exact Or.inr ⟨e, List.mem_cons_of_mem _ he, hc⟩
    | layout a b =>
      rcases ih _ h with h1 | ⟨e, he, hc⟩
      · exact Or.inl h1
      · exact Or.inr ⟨e, List.mem_cons_of_mem _ he, hc⟩
    | statistic a =>
      rcases ih _ h with h1 | ⟨e, he, hc⟩
      · exact Or.inl h1
      · exact Or.inr ⟨e, List.mem_cons_of_mem _ he, hc⟩
    | analysis a =>
      rcases ih _ h with h1 | ⟨e, he, hc⟩
      · exact Or.inl h1
      · exact Or.inr ⟨e, List.mem_cons_of_mem _ he, hc⟩
    | shared a =>
      rcases ih _ h with h1 | ⟨e, he, hc⟩
      · exact Or.inl h1
      · exact Or.inr ⟨e, List.mem_cons_of_mem _ he, hc⟩

/-- After a channel is reset, the legend no longer describes it. -/
theorem forget_removes (l : Ledger) (ch : Channel) :
    ch ∉ (legendItems (l.forgetChannel ch).entries).map Prod.fst := by
  intro h
  rcases legendFrom_keys [] _ ch h with h1 | ⟨e, he, hc⟩
  · simp at h1
  · simp only [Ledger.forgetChannel, List.mem_filter] at he
    simp [hc] at he

end GephiModel
