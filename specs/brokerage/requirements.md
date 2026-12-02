# Requirements Document

## Introduction

"She is the broker" is one of the claims anthropologists and organisational researchers make most,
and Gephi's only measure for it is betweenness. Betweenness counts shortest paths through a node.
It says nothing about whether the node's contacts are otherwise unconnected, and nothing about
which groups it connects. A node can score high on betweenness while every one of its contacts
knows every other.

Two standard families of measures, found in UCINET and SocNetV, answer the question directly.
Burt's constraint and effective size measure structural holes: how far a node's contacts are tied
to each other, and so how much the node controls what flows between them. Gould and Fernandez's
brokerage roles go further when the nodes belong to groups. For each two-step path a → v → c
where a and c are not tied, they ask which groups a, v and c belong to, which separates five
kinds of broker:
- the coordinator, inside one group;
- the itinerant, between members of a group it does not belong to;
- the representative, carrying its own group's ties outward;
- the gatekeeper, controlling what enters its group;
- the liaison, between two groups neither of which is its own.

This feature adds both families to Gephi AI, computed in the server from the full graph. It also
teaches `gephi_edge_sensitivity` and the claim-verifier to use them, so a broker claim is checked
with a brokerage measure and tested against changes in how ties were defined.

## Requirements

### Requirement 1: Structural holes [R1]
**User Story:** As a researcher, I want each node's constraint and effective size, so that I can say
whose contacts are otherwise unconnected rather than relying on betweenness.

#### Acceptance Criteria
1. WHEN the user asks for structural holes THEN the server SHALL report each node's Burt constraint, equal to networkx's `constraint` on the same graph within 1e-9.
2. WHEN the user asks for structural holes THEN the server SHALL report each node's effective size by Burt's definition (each contact counts 1 less its redundancy, where the contact's tie to a third party is scaled by the contact's own strongest tie), equal within 1e-9 to networkx's `effective_size` asked one node at a time, on every node with an outgoing tie when every weight is positive.
3. WHERE the user asks for weighted measures THEN the server SHALL use edge weights as tie strength, matching networkx called with `weight="weight"`.
4. IF a node has no ties THEN the server SHALL report its constraint and effective size as undefined, and SHALL NOT report them as 0.
5. WHEN the measures complete THEN the result SHALL list the nodes with the lowest constraint first, up to the number the user asks for (10 by default).

### Requirement 2: Gould-Fernandez brokerage roles [R2]
**User Story:** As a researcher whose nodes belong to groups, I want to know which kind of broker each
node is, so that I can say whether someone links groups or only works inside one.

#### Acceptance Criteria
1. WHEN the user names a node column of groups THEN the server SHALL count, for each node v, the two-step paths a → v → c in each of the five roles: coordinator, itinerant, representative, gatekeeper and liaison.
2. The server SHALL NOT count a two-step path a → v → c when a and c are directly tied, or when a and c are the same node.
3. WHILE the graph is undirected THEN the server SHALL count each unordered pair {a, c} once per broker and SHALL report representative and gatekeeper as one combined role, since direction cannot separate them.
4. IF a, v or c has no value in the group column THEN the server SHALL leave that path out and report how many paths were left out.
5. WHEN the counts complete THEN the result SHALL give each node's count per role and in total, and the top nodes per role up to the number the user asks for (10 by default).
6. WHEN a graph of 2,000 nodes and 10,000 edges is measured THEN the server SHALL return within 30 seconds.

### Requirement 3: Using the measures in Gephi [R3]
**User Story:** As a researcher making a map, I want to size or colour nodes by these measures, so
that the map shows the brokers the analysis found.

#### Acceptance Criteria
1. WHERE the user asks to write columns THEN the server SHALL add one node column per reported measure to the Gephi graph, holding the values the result reported.
2. WHEN the user does not ask to write columns THEN the server SHALL NOT send any request that writes to Gephi.
3. IF a column with the same name already exists and the user has not allowed overwriting THEN the server SHALL refuse and name the column.
4. IF the server reads fewer nodes or edges than the graph holds THEN the server SHALL refuse rather than measure part of the graph.

### Requirement 4: Broker claims in the claim-verifier [R4]
**User Story:** As someone checking a claim that a person is a broker, I want the check to use a
brokerage measure and to test it across tie definitions, so that the verdict rests on the right
evidence.

#### Acceptance Criteria
1. WHEN a `gephi_edge_sensitivity` claim of kind `top_rank` or `higher` names the metric `effective_size` THEN the check SHALL rank nodes by effective size, highest first.
2. WHEN a `gephi_edge_sensitivity` claim of kind `top_rank` or `higher` names the metric `constraint` THEN the check SHALL rank nodes by constraint, lowest first.
3. WHEN a `gephi_edge_sensitivity` claim names a brokerage role and a group column THEN the check SHALL rank nodes by their count in that role under each tie definition.
4. The claim-verifier agent and both copies of `claim-verification.md` SHALL route broker claims to constraint, effective size or brokerage roles, and SHALL NOT treat betweenness alone as evidence that a node brokers between groups.
5. WHEN the measures complete THEN the session receipt SHALL record which measures ran, the group column, and whether columns were written.
6. Each new tool SHALL appear in both copies of `tool-reference.md` with each of its parameters.
