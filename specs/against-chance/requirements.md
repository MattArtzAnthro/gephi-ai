# Requirements Document

## Introduction

The claim made most often about a social network is that groups keep to themselves: "the two
departments barely talk," "kin ties stay inside the lineage," "the codes cluster by theme." Gephi
can colour the groups and show that most ties look internal. It cannot say whether that is more
than the group sizes alone would produce. A large group has mostly internal ties even when ties
form at random. The same holds for clustering and communities: any graph with a few hubs shows
clustering, and Louvain finds high modularity even in random graphs.

UCINET, statnet and igraph answer this with a comparison against chance. They shuffle the group
labels to see how often a mixing pattern arises by luck, and rewire the ties while keeping each
node's degree to see whether clustering or modularity exceeds what the degrees produce. This
feature brings both comparisons to Gephi AI, computed in the server from a read of the full graph,
without changing anything in Gephi.

It pairs with `gephi_edge_sensitivity`. That tool asks whether a claim depends on how ties were
defined; this one asks whether the pattern differs from chance. The claim-verifier uses both, so a
reported finding can say "holds in 5 of 6 tie definitions, and more internal mixing than in 998 of
1,000 shuffles."

## Requirements

### Requirement 1: Measuring group mixing [R1]
**User Story:** As a researcher, I want the E-I index and assortativity of a group column, so that I
can state how far ties stay inside groups with a standard measure.

#### Acceptance Criteria
1. WHEN the user names a node column of groups THEN the server SHALL report the whole-graph E-I index, (external − internal) / (external + internal) ties.
2. WHEN the user names a node column of groups THEN the server SHALL report the E-I index of each group.
3. WHEN the user names a node column of groups THEN the server SHALL report the attribute assortativity coefficient, equal to networkx's `attribute_assortativity_coefficient` on the same graph within 1e-9.
4. WHERE the user marks the column numeric THEN the server SHALL report numeric assortativity, equal to networkx's `numeric_assortativity_coefficient` within 1e-9, instead of the E-I index.
5. IF a node has no value in the column THEN the server SHALL leave out every tie touching it and report how many ties and nodes were left out.
6. IF the column holds fewer than two groups among the measured nodes THEN the server SHALL refuse and say why the measure is undefined.

### Requirement 2: Mixing against shuffled groups [R2]
**User Story:** As a researcher, I want to know how often shuffled group labels produce mixing as
extreme as the observed, so that I can tell a real pattern from an effect of group sizes.

#### Acceptance Criteria
1. WHEN mixing is measured THEN the server SHALL compare each whole-graph measure with its value in graphs whose group labels were shuffled across the measured nodes, keeping every tie and every group's size.
2. WHEN the comparison completes THEN the server SHALL report the observed value, the mean of the shuffled values, and the range holding their middle 95%.
3. WHEN the comparison completes THEN the server SHALL report the share of shuffles at least as far from the shuffled mean as the observed value, computed as (k + 1) / (n + 1) so that it is never 0.
4. The server SHALL run 1,000 shuffles unless the user asks for between 100 and 10,000, and IF the user asks for a number outside that range THEN the server SHALL refuse.
5. WHEN the user gives a seed THEN the server SHALL return identical results for the same graph and seed.

### Requirement 3: Clustering and communities against rewired graphs [R3]
**User Story:** As a researcher, I want to compare clustering and community structure with graphs
that keep every node's degree, so that I do not report structure that any graph with these hubs
would show.

#### Acceptance Criteria
1. WHEN the user asks for a structure comparison THEN the server SHALL build rewired graphs in which every node keeps its degree.
2. WHILE the graph is directed THEN every rewired graph SHALL keep each node's in-degree and out-degree.
3. A rewired graph SHALL NOT contain a self-loop or a parallel edge.
4. WHEN the comparison completes THEN the server SHALL report the observed average clustering coefficient against the rewired graphs, with the mean, the middle 95% range and the share at least as large.
5. WHEN the comparison completes THEN the server SHALL report the modularity of the best Louvain partition of the observed graph against the best Louvain partition of each rewired graph, with the mean, the middle 95% range and the share at least as large.
6. The server SHALL build 100 rewired graphs unless the user asks for between 20 and 1,000, and IF the user asks for a number outside that range THEN the server SHALL refuse.
7. WHEN a graph of 2,000 nodes and 10,000 edges is compared against 100 rewired graphs THEN the server SHALL return within 60 seconds.

### Requirement 4: Reading the whole graph, writing nothing [R4]
**User Story:** As a researcher, I want the comparison to use every node and tie and to leave my
Gephi project untouched, so that I can run it at any point without side effects.

#### Acceptance Criteria
1. The comparison SHALL NOT send any request that writes to Gephi.
2. IF the server reads fewer nodes or edges than the graph holds THEN the server SHALL refuse rather than measure part of the graph.
3. WHEN the graph has self-loops or parallel edges THEN the server SHALL report how many it set aside and how.
4. IF the graph has more edges than the comparison's limit THEN the server SHALL refuse, state the limit, and suggest measuring a component or ego network in its own workspace.

### Requirement 5: Reporting the result honestly [R5]
**User Story:** As a researcher and as the claim-verifier, I want a plain sentence I can report and a
record of the test, so that the finding is stated with its comparison and can be traced later.

#### Acceptance Criteria
1. WHEN a comparison completes THEN the result SHALL include a sentence giving the observed value, the chance range and the number of shuffles or rewirings.
2. IF the share of chance results at least as extreme is above 0.05 THEN the sentence SHALL NOT describe the pattern as different from chance.
3. WHEN a comparison completes THEN the session receipt SHALL record the test, its column, the number of shuffles or rewirings, the seed, and the reported share.
4. The claim-verifier agent and both copies of `claim-verification.md` SHALL route claims that groups keep to themselves, and claims about clustering or communities, to this comparison.
5. The tool SHALL appear in both copies of `tool-reference.md` with each of its parameters.

### Requirement 6: Two-mode data against shuffled memberships [R6]
**User Story:** As a researcher who projected people from the events they attended, I want the
comparison to shuffle who attended what, so that I do not report clustering that any projection
shows: everyone at one event is tied to everyone else there, which closes triangles by itself.

#### Acceptance Criteria
1. WHEN the user names a mode column and the mode to keep THEN the server SHALL compare the projection's average clustering and modularity with projections of shuffled memberships.
2. Every shuffle SHALL keep the number of partners of each kept node and the number of kept nodes of each partner, and SHALL NOT repeat a membership.
3. WHEN a two-mode comparison completes THEN the sentence SHALL say that memberships were shuffled, and SHALL NOT say that ties were rewired.
4. IF only one of the mode column and the mode to keep is given, or the column does not hold two modes THEN the server SHALL refuse and say why.
5. IF the projection could hold more ties than the comparison's limit THEN the server SHALL refuse and state the limit.
6. WHEN a projection is made THEN its result SHALL say that the comparison belongs to the two-mode workspace, and how to run it.
7. WHEN the user gives a seed THEN the server SHALL return identical results for the same graph and seed.

### Requirement 7: Rules about who could belong to what [R7]
**User Story:** As a researcher whose people could only join some events (members of one chamber,
entrants of one sex), I want the shuffles to obey that rule, so that I do not report as choice a
pattern the rule makes, or miss one it hides.

#### Acceptance Criteria
1. WHEN the user names a rule column THEN every shuffle SHALL place a node only with a partner that shares one of its values in that column; values are separated by `|`, and a node or partner with no value is open to all.
2. Under a rule every shuffle SHALL still keep both sides' counts and repeat no membership.
3. The shuffles SHALL be able to reach every permitted table with those counts, each equally likely in the long run, whatever the rule.
4. WHEN a rule is given THEN the result SHALL also hold the comparison without it, and the sentence SHALL say when the rule accounts for a pattern or had hidden one, and when the two shares are too close to tell.
5. IF a recorded membership breaks the rule, the rule forbids nothing, or no permitted rearrangement is found THEN the server SHALL refuse and say why.
6. IF a rule column is given without the mode column and the mode to keep THEN the server SHALL refuse.
7. The result SHALL count the recorded memberships that every shuffle under the rule kept, and a note SHALL say so when there are any.
8. WHEN the user names a time column and a time rule THEN every shuffle SHALL place a node only with a partner whose time fits: no later than the node's (`not_later`), no earlier (`not_earlier`), or overlapping (`overlap`). A time is a year, a month, a day, or a range of them written `start/end`; the shorter one covers all of its span, and a node or partner with no time is open to all.
9. IF a time cannot be read, the time column and time rule are not given together, or the rule is unknown THEN the server SHALL refuse and name the value or the choices.
10. WHEN both a rule column and a time rule are given THEN a membership SHALL be permitted only by both.

### Requirement 8: Divided is not the same as correctly divided [R8]
**User Story:** As a researcher, I want to be told that a network more divided than chance can still
be divided wrongly by the algorithm, so that I do not name groups that are not there.

#### Acceptance Criteria
1. WHEN modularity is above what chance produces THEN the sentence SHALL say this does not show that the groups found are right, and name `gephi_community_stability`.
