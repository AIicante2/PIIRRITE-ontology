# Extended validation competency questions (XCQ)

This file is **generated** from the headers of the queries `modelet_5/queries/xcq/XCQ_*.rq`: edit the queries,
then regenerate it. The XCQs live next to the competency questions of the paper (`CQs.md`: SCQ, RCQ, VCQ, FCQ)
without replacing them. They are more exhaustive and **each one carries its expected answer**:
`modelet_5/scripts/validation.py` runs them (pyoxigraph, FROM clauses kept as for Fuseki) and gives a verdict:
pass, fail or informative. Each question is given in English, then in French.

Expected answer rules (`# expected:` lines of each query):
- `rows = n`, `rows >= n`, `rows <= n`: number of rows of the result;
- `ask = true|false`: answer of an ASK query;
- `?variable = value` (or `!=`, `>=`, `<=`): applies to **every** row; numeric value, `"text"` or `<IRI>`;
- `informative`: no verdict, the answer is to be read.

Groups E and F rely on a test set (`queries/xcq/fixtures/rules-profiles.trig`: shared Conditions and three
profiles, IRIs in `example.org`) loaded into the graphs `graph/rules` and `graph/profiles` of the local store
only.

Operator convention (comment of `piirrite:hasOperator`): **required value OPERATOR observed value**.
"Intensity lower than 0.5" is therefore written `0.5 GREATER_THAN intensity`.

# Group A — Entities and geometry
*Entités et géométrie*

### $XCQ_{A1}$
Which entities have a geometry whose type differs from the one of their class?
*Quelles entités ont une géométrie d'un autre type que celui de leur classe ?*

*Checks:* FCQ_1 on the data: point, line or polygon depending on the class (multipolygons are split).

*Expected answer:* `rows = 0` — [`XCQ_A1.rq`](../modelet_5/queries/xcq/XCQ_A1.rq)

### $XCQ_{A2}$
Which geo:sfContains links are contradicted by the geometries (contained entity more than 1 m away)?
*Quelles inclusions geo:sfContains sont démenties par la géométrie (contenu à plus de 1 m du contenant) ?*

*Checks:* The containments taken from osm2rdf, redistributed to the polygons of split multipolygons and checked during assembly (osm2rdf made AGORAé be contained in a patio 56 m away).

*Expected answer:* `rows = 0` — [`XCQ_A2.rq`](../modelet_5/queries/xcq/XCQ_A2.rq)

### $XCQ_{A3}$
How many entities are there on each floor of a given building (Lippmann)?
*Combien d'entités y a-t-il à chaque étage d'un bâtiment donné (Lippmann) ?*

*Checks:* Containment combined with the level (decimal Level): the basis of questions such as "on the ground floor of building X".

*Expected answer:* `rows >= 2` — [`XCQ_A3.rq`](../modelet_5/queries/xcq/XCQ_A3.rq)

### $XCQ_{A4}$
Which buildings have no entrance on their outline (within 1 m)?
*Quels bâtiments n'ont aucune entrée sur leur contour (à 1 m près) ?*

*Checks:* Access to buildings: a building without a mapped entrance can be neither the start nor the end of a route.

*Expected answer:* `informative` — [`XCQ_A4.rq`](../modelet_5/queries/xcq/XCQ_A4.rq)

### $XCQ_{A5}$
Which areas share the same source (split multipolygons)?
*Quelles zones partagent une même source (multipolygones découpés) ?*

*Checks:* The splitting of multipolygons: 18 OSM relations, each into several areas (OSM dump of 2026-12-08; 15 with the 2025 dump).

*Expected answer:* `rows = 18` — [`XCQ_A5.rq`](../modelet_5/queries/xcq/XCQ_A5.rq)

### $XCQ_{A6}$
Does any entity IRI reveal its source?
*Un IRI d'entité révèle-t-il sa source ?*

*Checks:* Opaque IRIs: v5 UUIDs under …/data/environment/, never the name of the source.

*Expected answer:* `ask = false` — [`XCQ_A6.rq`](../modelet_5/queries/xcq/XCQ_A6.rq)

# Group B — Navigation graph
*Graphe de navigation*

### $XCQ_{B1}$
Which edges, vertical links aside, have a zero length?
*Quelles arêtes, hors liaisons verticales, ont une longueur nulle ?*

*Checks:* An edge of zero planar length is a drawing error, except for a vertical connection (elevator, stairwell): its stored length is that of its steps or the height it climbs, see XCQ_B9. Six entrance connections are 8 mm long (entrance lying on the path): positive, hence accepted.

*Expected answer:* `rows = 0` — [`XCQ_B1.rq`](../modelet_5/queries/xcq/XCQ_B1.rq)

### $XCQ_{B2}$
Is the geo:sfTouches relation between edges symmetric?
*La relation geo:sfTouches entre arêtes est-elle symétrique ?*

*Checks:* An undirected navigation graph: if a touches b, b touches a.

*Expected answer:* `rows = 0` — [`XCQ_B2.rq`](../modelet_5/queries/xcq/XCQ_B2.rq)

### $XCQ_{B3}$
Which edges have no neighbour?
*Quelles arêtes n'ont aucune voisine ?*

*Checks:* Isolated edges: unusable for a route (often drawing errors in OSM, see osm-to-fix.csv).

*Expected answer:* `informative` — [`XCQ_B3.rq`](../modelet_5/queries/xcq/XCQ_B3.rq)

### $XCQ_{B4}$
How many edges can be reached from a given edge?
*Combien d'arêtes sont atteignables depuis une arête donnée ?*

*Checks:* The connectivity of the graph (main component at 97 % when the graph was built), by closure of geo:sfTouches.

*Expected answer:* `?reachable >= 7500` — [`XCQ_B4.rq`](../modelet_5/queries/xcq/XCQ_B4.rq)

### $XCQ_{B5}$
Which edges change floor without being stairs or an elevator?
*Quelles arêtes changent d'étage sans être un escalier ni un ascenseur ?*

*Checks:* The consistency of levels: only vertical connections should carry several Level values.

*Expected answer:* `rows = 0` — [`XCQ_B5.rq`](../modelet_5/queries/xcq/XCQ_B5.rq)

### $XCQ_{B6}$
Which links are derived, of which kind, and derived from what?
*Quelles liaisons sont déduites, de quel type, et dérivées de quoi ?*

*Checks:* The derived connections (entrances, elevators, stairwells) and their origin, which must exist.

*Expected answer:* `rows >= 3`; `?missingOrigins = 0` — [`XCQ_B6.rq`](../modelet_5/queries/xcq/XCQ_B6.rq)

### $XCQ_{B7}$
Which possible waypoints (toilets, vending machines, bins, benches) are passed by no edge?
*Quels points de passage possibles (toilettes, distributeurs, poubelles, bancs) ne sont longés par aucune arête ?*

*Checks:* The waypoints of OPALE: a point that no edge passes by cannot be visited.

*Expected answer:* `informative` — [`XCQ_B7.rq`](../modelet_5/queries/xcq/XCQ_B7.rq)

### $XCQ_{B8}$
Which toilet areas are neither crossed by an edge nor contain one?
*Quelles zones de toilettes ne sont ni traversées par une arête ni ne contiennent d'arête ?*

*Checks:* 218 of the 231 toilets are areas, which passesBy (towards points) does not connect: how can they be reached?

*Expected answer:* `informative` — [`XCQ_B8.rq`](../modelet_5/queries/xcq/XCQ_B8.rq)

### $XCQ_{B9}$
Which edges have a stored length that is zero, shorter than their line, or longer than their equivalent length?
*Quelles arêtes ont une longueur stockée nulle, plus courte que leur ligne, ou plus longue que leur longueur équivalente ?*

*Checks:* The length (weight of the shortest path) and the equivalent length (to which the cost is proportional) are stored on each edge. The router relies on both orders: a path is never shorter than the straight line between its ends, and an obstacle never makes a path easier. Tolerance: 1 cm (rounding).

*Expected answer:* `rows = 0` — [`XCQ_B9.rq`](../modelet_5/queries/xcq/XCQ_B9.rq)

# Group C — Property values and vocabulary
*Valeurs de propriété et vocabulaire*

### $XCQ_{C1}$
What is the distribution of Highway values over the edges?
*Quelle est la distribution des valeurs de Highway sur les arêtes ?*

*Checks:* Reading an enumeration property, the basis of Conditions on the type of way.

*Expected answer:* `rows >= 5` — [`XCQ_C1.rq`](../modelet_5/queries/xcq/XCQ_C1.rq)

### $XCQ_{C2}$
Which values fall outside the enumeration of their property?
*Quelles valeurs sortent de l'énumération de leur propriété ?*

*Checks:* OSM values outside the list, kept and flagged as warnings by SHACL: a gap accepted at first (6 pairs, 22 values), raised to 44 pairs with the OSM dump of 2026-12-08 (area extended to the elements that touch the outline); the rule makes sure it does not grow.

*Expected answer:* `rows <= 44` — [`XCQ_C2.rq`](../modelet_5/queries/xcq/XCQ_C2.rq)

### $XCQ_{C3}$
Which observed properties have no description sheet?
*Quelles propriétés observées n'ont pas de fiche ?*

*Checks:* Uncurated properties (value kept as text, datatype not checked): records to be written later.

*Expected answer:* `informative` — [`XCQ_C3.rq`](../modelet_5/queries/xcq/XCQ_C3.rq)

### $XCQ_{C4}$
Which numeric values do not carry the unit of their property?
*Quelles valeurs numériques n'ont pas l'unité de leur propriété ?*

*Checks:* The consistency of QUDT units between a value (saref:isMeasuredIn) and its property (qudt:applicableUnit).

*Expected answer:* `rows = 0` — [`XCQ_C4.rq`](../modelet_5/queries/xcq/XCQ_C4.rq)

### $XCQ_{C5}$
Which vocabulary concepts lack a French and an English label?
*Quels concepts du vocabulaire n'ont pas de libellé en français et en anglais ?*

*Checks:* The vocabulary must be displayable in both languages of OPALE (curated properties, allowed values, entity kinds).

*Expected answer:* `rows = 0` — [`XCQ_C5.rq`](../modelet_5/queries/xcq/XCQ_C5.rq)

### $XCQ_{C6}$
Does any value refer to zero or two properties, or have two validity windows?
*Une valeur se rapporte-t-elle à zéro ou deux propriétés, ou a-t-elle deux fenêtres de validité ?*

*Checks:* RCQ_3 and RCQ_4, axioms of the TBox.

*Expected answer:* `ask = false` — [`XCQ_C6.rq`](../modelet_5/queries/xcq/XCQ_C6.rq)

# Group D — Time and context
*Temps et contexte dynamique*

### $XCQ_{D1}$
Which values of an entity are valid at a given instant (values without a window included)?
*Quelles valeurs d'une entité sont valides à un instant donné (valeurs sans fenêtre comprises) ?*

*Checks:* The common temporal pattern: a value without a window is eternal (comment of hasTemporalValidity), a window reads [begin, end[. Here a pollen area on 27 April 2026 at noon.

*Expected answer:* `rows = 2` — [`XCQ_D1.rq`](../modelet_5/queries/xcq/XCQ_D1.rq)

### $XCQ_{D2}$
Do validity windows overlap for the same entity and property?
*Des fenêtres de validité se chevauchent-elles pour une même entité et une même propriété ?*

*Checks:* At a given instant, a property of an entity has only one value (hourly weather series, pollen windows).

*Expected answer:* `rows = 0` — [`XCQ_D2.rq`](../modelet_5/queries/xcq/XCQ_D2.rq)

### $XCQ_{D3}$
Which values apply to a given edge at a given instant, its own and those of the context areas it crosses?
*Quelles valeurs s'appliquent à une arête donnée à un instant donné, les siennes et celles des zones de contexte qu'elle traverse ?*

*Checks:* What the cost computation will read for an edge: its eternal values and the weather of the hour (7 June 2026, 2 pm).

*Expected answer:* `rows >= 9` — [`XCQ_D3.rq`](../modelet_5/queries/xcq/XCQ_D3.rq)

### $XCQ_{D4}$
Which period does the weather series cover, and does it have gaps?
*Quelle période couvre la série météo, et a-t-elle des trous ?*

*Checks:* A continuous hourly series: each window end is the beginning of the next one (except the last).

*Expected answer:* `?gaps = 0`; `?values = 96` — [`XCQ_D4.rq`](../modelet_5/queries/xcq/XCQ_D4.rq)

### $XCQ_{D5}$
Which edges cross a pollen area with an intensity above 0.5 on 20 April 2026?
*Quelles arêtes traversent une zone de pollen d'intensité supérieure à 0,5 le 20 avril 2026 ?*

*Checks:* VCQ_06 generalised to a threshold: windows valid on that day (end excluded) and the edge → zone links computed at assembly.

*Expected answer:* `rows = 2` — [`XCQ_D5.rq`](../modelet_5/queries/xcq/XCQ_D5.rq)

### $XCQ_{D6}$
Are the context links of the graph exactly those defined by the published rule?
*Les liens de contexte du graphe sont-ils exactement ceux que définit la règle publiée ?*

*Checks:* rules/context-links.rq (geof:relate with T********) against the piirrite:isContextualisedBy links materialised by context.py, both ways.

*Expected answer:* `rows = 0` — [`XCQ_D6.rq`](../modelet_5/queries/xcq/XCQ_D6.rq)

# Group E — Requirements and shared Conditions
*Exigences et Conditions partagées (jeu d’essai)*

### $XCQ_{E1}$
Which atomic conditions, on which properties, make up the tree of a requirement?
*Quelles conditions atomiques, et sur quelles propriétés, composent l'arbre d'une exigence ?*

*Checks:* Going down the tree of a shared Condition to its leaves (requirement "no stairs" of profile A).

*Expected answer:* `rows = 2` — [`XCQ_E1.rq`](../modelet_5/queries/xcq/XCQ_E1.rq)

### $XCQ_{E2}$
Which shared Conditions are used by at least two requirements?
*Quelles Conditions partagées servent à au moins deux exigences ?*

*Checks:* The point of decoupling profiles and Conditions: a Condition written once, reused by several profiles.

*Expected answer:* `rows = 6` — [`XCQ_E2.rq`](../modelet_5/queries/xcq/XCQ_E2.rq)

### $XCQ_{E3}$
Which shared Conditions are used by no requirement?
*Quelles Conditions partagées ne servent à aucune exigence ?*

*Checks:* Conditions managed as entities in their own right: find the orphan ones (the test set has one, gravel).

*Expected answer:* `rows = 1` — [`XCQ_E3.rq`](../modelet_5/queries/xcq/XCQ_E3.rq)

### $XCQ_{E4}$
Which requirements are mandatory (importance INF)?
*Quelles exigences sont obligatoires (importance INF) ?*

*Checks:* Importance INF, allowed by the TBox: an edge that breaks it is forbidden.

*Expected answer:* `rows = 2` — [`XCQ_E4.rq`](../modelet_5/queries/xcq/XCQ_E4.rq)

### $XCQ_{E5}$
Which properties targeted by a condition are never observed in the environment?
*Quelles propriétés visées par une condition ne sont jamais observées dans l'environnement ?*

*Checks:* A single layer of properties: a condition targets only one observed property.

*Expected answer:* `rows = 0` — [`XCQ_E5.rq`](../modelet_5/queries/xcq/XCQ_E5.rq)

### $XCQ_{E6}$
Which conditions are incompatible with their target property?
*Quelles conditions sont incompatibles avec la propriété visée ?*

*Checks:* Required value outside the enumeration, order operator on a text, or property with a unit compared with a text.

*Expected answer:* `rows = 0` — [`XCQ_E6.rq`](../modelet_5/queries/xcq/XCQ_E6.rq)

### $XCQ_{E7}$
Which composed conditions have a number of operands contrary to their operator?
*Quelles conditions composées ont un nombre d'opérandes contraire à leur opérateur ?*

*Checks:* NOT has one operand, AND and OR two (the TBox allows 1 or 2 without telling them apart).

*Expected answer:* `rows = 0` — [`XCQ_E7.rq`](../modelet_5/queries/xcq/XCQ_E7.rq)

### $XCQ_{E8}$
Which profiles share at least one Condition with a given profile?
*Quels profils partagent au moins une Condition avec un profil donné ?*

*Checks:* Proximity between profiles, through shared Conditions (profile A).

*Expected answer:* `rows = 1` — [`XCQ_E8.rq`](../modelet_5/queries/xcq/XCQ_E8.rq)

### $XCQ_{E9}$
Which required values are not in the canonical unit of their target property?
*Quelles valeurs exigées ne sont pas dans l'unité canonique de leur propriété cible ?*

*Checks:* Units assumption of the TBox (piirrite:RequiredValue): a quantitative required value carries saref:isMeasuredIn, equal to the qudt:applicableUnit of the target property (or unit:M for a distance factor), so that the comparison with the observed value is direct.

*Expected answer:* `rows = 0` — [`XCQ_E9.rq`](../modelet_5/queries/xcq/XCQ_E9.rq)

# Group F — Matching requirements with the environment
*Rencontre exigences × environnement*

### $XCQ_{F1}$
Which edges satisfy a given atomic condition?
*Quelles arêtes satisfont une condition atomique donnée ?*

*Checks:* The evaluation of a leaf, whatever its operator (here "steps way": 103 edges with the OSM dump of 2026-12-08, 75 with the 2025 one).

*Expected answer:* `?edges = 103` — [`XCQ_F1.rq`](../modelet_5/queries/xcq/XCQ_F1.rq)

### $XCQ_{F2}$
Which edges satisfy a full tree, NOT(OR(steps way, indoor stairs))?
*Quelles arêtes satisfont un arbre complet, NOT(OR(voie en escalier, escalier intérieur)) ?*

*Checks:* What a compiler of requirements generates for a tree. Open world: an edge without a value for the target property satisfies the NOT.

*Expected answer:* `?satisfying = 7823` — [`XCQ_F2.rq`](../modelet_5/queries/xcq/XCQ_F2.rq)

### $XCQ_{F3}$
For a profile, which edges break a mandatory requirement?
*Pour un profil, quelles arêtes enfreignent une exigence obligatoire ?*

*Checks:* The forbidden edges (importance INF) of profile A: those where "stairs" is true, complement of XCQ_F2.

*Expected answer:* `?forbidden = 273` — [`XCQ_F3.rq`](../modelet_5/queries/xcq/XCQ_F3.rq)

### $XCQ_{F4}$
Does a condition on a context area apply to the edges crossing it?
*Une condition sur une zone de contexte s'applique-t-elle aux arêtes qui la traversent ?*

*Checks:* "Little pollen" (profile B, mandatory) on 20 April 2026: areas where it is false and the edges concerned, through inherited values (path piirrite:isContextualisedBy/saref:hasPropertyValue).

*Expected answer:* `rows = 2` — [`XCQ_F4.rq`](../modelet_5/queries/xcq/XCQ_F4.rq)

### $XCQ_{F5}$
With a distance factor, which benches are less than 50 m from a given edge?
*Avec un facteur de distance, quels bancs sont à moins de 50 m d'une arête donnée ?*

*Checks:* The "as the crow flies" distance factor of "bench nearby" (50 GREATER_THAN distance), with geof:distance.

*Expected answer:* `rows >= 1` — [`XCQ_F5.rq`](../modelet_5/queries/xcq/XCQ_F5.rq)

# Group G — Provenance and metadata
*Provenance et métadonnées*

### $XCQ_{G1}$
Under which licence is each entity published?
*Sous quelle licence chaque entité est-elle publiée ?*

*Checks:* The licence is carried by the named graph (graph/environment: ODbL, since it contains OSM data).

*Expected answer:* `rows = 1`; `?licence = <https://opendatacommons.org/licenses/odbl/1-0/>` — [`XCQ_G1.rq`](../modelet_5/queries/xcq/XCQ_G1.rq)

### $XCQ_{G2}$
Which datasets are not fully described (French and English titles, description, licence)?
*Quels jeux de données ne sont pas entièrement décrits (titres FR et EN, description, licence) ?*

*Checks:* The DCAT metadata of each source and of the vocabulary.

*Expected answer:* `rows = 0` — [`XCQ_G2.rq`](../modelet_5/queries/xcq/XCQ_G2.rq)

### $XCQ_{G3}$
When was each dataset last modified, and generated?
*Quelle est la date de la dernière modification de chaque jeu de données, et de sa génération ?*

*Checks:* The freshness of the sources (frozen OSM dump) and the assembly date.

*Expected answer:* `rows >= 4` — [`XCQ_G3.rq`](../modelet_5/queries/xcq/XCQ_G3.rq)

### $XCQ_{G4}$
Which entities have several sources?
*Quelles entités ont plusieurs sources ?*

*Checks:* A single source per entity today; prepares the arrival of sources through APIs.

*Expected answer:* `rows = 0` — [`XCQ_G4.rq`](../modelet_5/queries/xcq/XCQ_G4.rq)
