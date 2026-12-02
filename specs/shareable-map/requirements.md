# Requirements Document

## Introduction

Gephi's output ends at a static image. A researcher who wants a collaborator, a research
participant, or a reader of a paper's supplementary materials to explore a network has to send a
PNG and explain it, or send a Gephi project the other person cannot open. Tools such as Retina,
Gephi Lite and Kumu let someone else search a map, zoom, and click a node to see what it is.
Gephi AI already draws an interactive view inside the chat (`gephi_view_graph`), but that view
lives and dies in one conversation.

This feature writes the current graph as one HTML file that opens in any browser, offline, with
search, zoom and node details. It carries the map's caption and legend, so the file can be read
without its author present, which is the rule Gephi AI already applies to every export.

Network data in this field is often about people. An interview network's node labels may be
participants' names, and its columns may hold what they said. A shared file outlives the
conversation that made it, so the person exporting chooses exactly which columns go in. The file
never carries anything they did not choose, and they can strip names entirely.

## Requirements

### Requirement 1: A self-contained interactive file [R1]
**User Story:** As a researcher, I want to save the current Gephi map as a single file anyone can
open in a browser, so that collaborators and readers can explore it without Gephi or a network
connection.

#### Acceptance Criteria
1. WHEN the user exports a web map THEN the server SHALL write one HTML file at the given path holding every exported node's position, colour, size and label, and every exported edge.
2. The written file SHALL NOT load any resource from the network: no external script, stylesheet, font or image, and no fetch or XHR call.
3. WHEN the file is opened in a browser with the network disabled THEN the page SHALL draw every exported node.
4. WHEN the reader drags or scrolls on the map THEN the page SHALL pan and zoom the map.
5. IF every node sits at the same position THEN the server SHALL refuse the export and name a layout tool to run first.
6. IF the file cannot be written THEN the server SHALL return an error naming the path and SHALL NOT report success.
7. The export SHALL contain the same nodes and edges as `gephi_export_gexf` would write at the same moment.

### Requirement 2: Finding and inspecting nodes [R2]
**User Story:** As a reader of a shared map, I want to search for a node and click it to see its
details, so that I can find the people or concepts I care about without knowing where they sit.

#### Acceptance Criteria
1. WHEN the reader types into the search box THEN the page SHALL highlight every node whose label contains the text, ignoring case.
2. WHEN the reader clicks a node THEN the page SHALL show its label and the value of each column included in the export.
3. WHEN the reader clicks a node THEN the page SHALL highlight that node's neighbours and dim the rest.
4. The search box SHALL be reachable with the Tab key and SHALL carry an accessible label.
5. WHEN the reader clears the search box THEN the page SHALL restore every node to its exported style.

### Requirement 3: The person exporting chooses what is shared [R3]
**User Story:** As a researcher whose data is about people, I want to choose exactly which columns
go into a shared map and to be able to remove names, so that a file I hand on cannot expose what
participants did not agree to share.

#### Acceptance Criteria
1. WHEN the user names columns to include THEN the file SHALL carry the values of those node columns and no other node column.
2. WHEN the user names no columns THEN the file SHALL carry no node column values.
3. The file SHALL NOT contain any value from a node or edge column the user did not include.
4. The file SHALL NOT carry any edge column value other than the edge weight.
5. WHERE the user asks for an anonymous export THEN the file SHALL NOT contain any node id or node label from the graph, and SHALL name nodes by sequential numbers.
6. IF a named column does not exist THEN the server SHALL refuse the export and list the node columns that do.
7. WHEN the export succeeds THEN the result SHALL list the columns written, so the user can confirm what the file shares.

### Requirement 4: Caption and legend travel with the map [R4]
**User Story:** As a reader who never saw the analysis, I want the map to say what it shows and what
its colours and sizes mean, so that I read it correctly.

#### Acceptance Criteria
1. IF the caption is missing or blank THEN the server SHALL refuse the export.
2. WHEN the file is opened THEN the page SHALL show the caption without any interaction.
3. WHEN a colour or size mapping on a column included in the export (or on the edge weight) was applied through Gephi AI in this session THEN the page SHALL show the legend entries `gephi_export_legend` would draw for that mapping.
4. IF no mapping was recorded in this session THEN the file SHALL carry no legend, and the result SHALL say the legend was left out and why.
5. IF a recorded mapping is on a column the user did not include THEN the file SHALL leave that mapping's legend entries out, and the result SHALL name the column and say that including it would add its legend.

### Requirement 5: Large graphs are never trimmed silently [R5]
**User Story:** As a researcher sharing a large network, I want to know when the file shows only
part of it, so that no reader mistakes a trimmed map for the whole network.

#### Acceptance Criteria
1. IF the graph has more nodes than the export limit AND the user has not allowed trimming THEN the server SHALL refuse the export and state the node count and the limit.
2. WHEN the user allows trimming of a graph over the limit THEN the file SHALL keep the highest-degree nodes up to the limit.
3. WHEN the file shows part of the graph THEN the page SHALL state how many of how many nodes and edges it shows, without any interaction.
4. WHEN a graph of 5,000 nodes and 20,000 edges is exported THEN the server SHALL write the file within 10 seconds.

### Requirement 6: The export is on the record [R6]
**User Story:** As a researcher writing up methods, I want the session receipt to record what was
shared, so that I can say later exactly which data left the project.

#### Acceptance Criteria
1. WHEN an export succeeds THEN the session receipt SHALL record the file path, the columns written, whether the export was anonymous, and the node and edge counts.
2. The export SHALL NOT change the graph, its layout or its styling in Gephi.
3. The tool SHALL appear in both copies of `tool-reference.md` with each of its parameters.
