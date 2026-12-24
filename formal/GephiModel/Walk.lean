/-
  mcp-server/chance.py: _PermittedWalk.take_out and settle.

  A shuffle under a rule takes one membership out, which leaves its node loose and a gap at its
  partner. The loose node then goes to a partner it could belong to, and displaces a member there
  unless the gap is there. The theorems hold for any number of memberships, any walk and any rule.
  They do not show that walks reach every permitted table or that none is favoured:
  tests/test_chance_rules.py checks that on small tables, on the code itself.
-/
namespace GephiModel

abbrev Membership := Nat × Nat

/-- A table with one membership out: who is loose, and which partner has the gap. -/
structure Open where
  ties : List Membership
  loose : Nat
  gap : Nat
deriving DecidableEq

def takeOut (table : List Membership) (m : Membership) : Open :=
  ⟨table.erase m, m.1, m.2⟩

/-- The loose node takes the place of `member` at `partner`. Nothing happens when it is there
    already, when the rule forbids it, or when `member` is not there. -/
def displace (ok : Membership → Bool) (s : Open) (partner member : Nat) : Open :=
  if ok (s.loose, partner) ∧ (s.loose, partner) ∉ s.ties ∧ (member, partner) ∈ s.ties then
    ⟨(s.loose, partner) :: s.ties.erase (member, partner), member, s.gap⟩
  else s

/-- The table once the loose node fills the gap. -/
def close (s : Open) : List Membership := (s.loose, s.gap) :: s.ties

/-- A walk given by its choices, under a rule that forbids nothing. The last choice is the gap. -/
def walk (table : List Membership) (out : Membership) (choices : List (Nat × Nat)) :
    List Membership :=
  close (choices.dropLast.foldl (fun s c => displace (fun _ => true) s c.1 c.2) (takeOut table out))

example : walk [(1, 10), (2, 20)] (1, 10) [(20, 2), (10, 0)] = [(2, 10), (1, 20)] := by decide
example : walk [(1, 10), (2, 20), (3, 30)] (1, 10) [(20, 2), (30, 3), (10, 0)] = [(3, 10), (2, 30), (1, 20)] := by decide
example : walk [(1, 10), (2, 20), (1, 20)] (1, 10) [(20, 2), (10, 0)] = [(1, 10), (2, 20), (1, 20)] := by decide

/-- What a table with one membership out must satisfy at every step of a walk from `table`. -/
structure Sound (ok : Membership → Bool) (table : List Membership) (s : Open) : Prop where
  nodes : ∀ a, ((close s).map Prod.fst).count a = (table.map Prod.fst).count a
  partners : ∀ b, ((close s).map Prod.snd).count b = (table.map Prod.snd).count b
  permitted : ∀ m ∈ s.ties, ok m = true
  nodup : s.ties.Nodup

theorem takeOut_sound {ok : Membership → Bool} {table : List Membership} {m : Membership}
    (hm : m ∈ table) (hok : ∀ x ∈ table, ok x = true) (hn : table.Nodup) :
    Sound ok table (takeOut table m) := by
  have hp : (close (takeOut table m)).Perm table := (List.perm_cons_erase hm).symm
  exact ⟨fun a => (hp.map Prod.fst).count_eq a, fun b => (hp.map Prod.snd).count_eq b,
    fun x hx => hok x (List.mem_of_mem_erase hx), hn.erase m⟩

theorem displace_sound {ok : Membership → Bool} {table : List Membership} {s : Open}
    (h : Sound ok table s) (partner member : Nat) :
    Sound ok table (displace ok s partner member) := by
  unfold displace
  split
  · rename_i hc
    obtain ⟨hok, hnew, hmem⟩ := hc
    have hp := List.perm_cons_erase hmem
    refine ⟨fun a => ?_, fun b => ?_, fun x hx => ?_, ?_⟩
    · rw [← h.nodes a]
      have := (hp.map Prod.fst).count_eq a
      simp only [close, List.map_cons, List.count_cons] at this ⊢
      omega
    · rw [← h.partners b]
      have := (hp.map Prod.snd).count_eq b
      simp only [close, List.map_cons, List.count_cons] at this ⊢
      omega
    · rcases List.mem_cons.mp hx with rfl | hx
      · exact hok
      · exact h.permitted x (List.mem_of_mem_erase hx)
    · exact List.nodup_cons.mpr ⟨fun hx => hnew (List.mem_of_mem_erase hx), h.nodup.erase _⟩
  · exact h

/-- However long the walk, the table it closes keeps every node's number and every partner's
    size, breaks no rule and repeats nothing. -/
theorem closed_table_sound {ok : Membership → Bool} {table : List Membership} {s : Open}
    (h : Sound ok table s) (hok : ok (s.loose, s.gap) = true) (hnew : (s.loose, s.gap) ∉ s.ties) :
    (∀ a, ((close s).map Prod.fst).count a = (table.map Prod.fst).count a) ∧
    (∀ b, ((close s).map Prod.snd).count b = (table.map Prod.snd).count b) ∧
    (∀ m ∈ close s, ok m = true) ∧ (close s).Nodup := by
  refine ⟨h.nodes, h.partners, fun m hm => ?_, List.nodup_cons.mpr ⟨hnew, h.nodup⟩⟩
  rcases List.mem_cons.mp hm with rfl | hm
  · exact hok
  · exact h.permitted m hm

/-- The displaced node can go straight back: every step has a reverse, and the rule allows it. -/
theorem displace_undone {ok : Membership → Bool} {s : Open} {partner member : Nat}
    (hs : ∀ m ∈ s.ties, ok m = true) (hn : s.ties.Nodup)
    (hok : ok (s.loose, partner) = true) (hnew : (s.loose, partner) ∉ s.ties)
    (hmem : (member, partner) ∈ s.ties) :
    let back := displace ok (displace ok s partner member) partner s.loose
    back.loose = s.loose ∧ back.gap = s.gap ∧ back.ties.Perm s.ties := by
  have hne : (member, partner) ≠ (s.loose, partner) := fun e => hnew (e ▸ hmem)
  have h1 : displace ok s partner member =
      ⟨(s.loose, partner) :: s.ties.erase (member, partner), member, s.gap⟩ := by
    unfold displace; exact ite_eq_left ⟨hok, hnew, hmem⟩
  have hout : (member, partner) ∉ (s.loose, partner) :: s.ties.erase (member, partner) := by
    intro hx
    rcases List.mem_cons.mp hx with e | hx
    · exact hne e
    · exact (List.Nodup.not_mem_erase hn) hx
  simp only [h1]
  unfold displace
  rw [ite_eq_left ⟨hs _ hmem, hout, List.mem_cons_self⟩]
  refine ⟨rfl, rfl, ?_⟩
  simp only [List.erase_cons_head]
  exact (List.perm_cons_erase hmem).symm

end GephiModel
