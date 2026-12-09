# Extended validation competency questions (XCQ)

Ce fichier est **généré** à partir des en-têtes des requêtes `modelet_5/queries/xcq/XCQ_*.rq` : modifier les
requêtes, puis régénérer. Les XCQ vivent à côté des questions de compétence de l’article (`CQs.md` : SCQ, RCQ,
VCQ, FCQ) sans les remplacer. Elles sont plus exhaustives et **chacune porte sa réponse attendue** :
`modelet_5/scripts/validation.py` les exécute (pyoxigraph, clauses FROM gardées comme pour Fuseki) et rend un
verdict réussi / échec / informatif.

Règles de réponse attendue (lignes `# attendu :` de chaque requête) :
- `lignes = n`, `lignes >= n`, `lignes <= n` : nombre de lignes du résultat ;
- `ask = vrai|faux` : réponse d’une requête ASK ;
- `?variable = valeur` (ou `!=`, `>=`, `<=`) : vaut pour **toutes** les lignes ; valeur numérique, `"texte"` ou
  `<IRI>` ;
- `informatif` : pas de verdict, la réponse est à lire.

Les groupes E et F s’appuient sur un jeu d’essai (`queries/xcq/fixtures/rules-profiles.trig` : Conditions
partagées et trois profils, IRI en `example.org`) chargé dans les graphes `graph/rules` et `graph/profiles` du
magasin local seulement. Il sera remplacé par les vraies Conditions partagées à l’étape 3.

Convention des opérateurs (commentaire de `piirrite:hasOperator`) : **valeur exigée OPÉRATEUR valeur observée**.
« Intensité inférieure à 0,5 » s’écrit donc `0.5 GREATER_THAN intensité`.

# Group A — Entities and geometry
*Entités et géométrie*

### $XCQ_{A1}$
Which entities have a geometry whose type differs from the one of their class?
*Quelles entités ont une géométrie d'un autre type que celui de leur classe ?*

*Checks:* FCQ_1 sur les données : point, ligne ou polygone selon la classe (multipolygones découpés le 2026-11-12).

*Expected answer:* `lignes = 0` — [`XCQ_A1.rq`](../modelet_5/queries/xcq/XCQ_A1.rq)

### $XCQ_{A2}$
Which geo:sfContains links are contradicted by the geometries (contained entity more than 1 m away)?
*Quelles inclusions geo:sfContains sont démenties par la géométrie (contenu à plus de 1 m du contenant) ?*

*Checks:* Les inclusions reprises d'osm2rdf, redistribuées aux polygones des multipolygones découpés et vérifiées à l'assemblage (osm2rdf faisait contenir AGORAé dans un patio à 56 m).

*Expected answer:* `lignes = 0` — [`XCQ_A2.rq`](../modelet_5/queries/xcq/XCQ_A2.rq)

### $XCQ_{A3}$
How many entities are there on each floor of a given building (Lippmann)?
*Combien d'entités y a-t-il à chaque étage d'un bâtiment donné (Lippmann) ?*

*Checks:* L'inclusion combinée à l'étage (Level décimal) : la base des questions « au rez-de-chaussée du bâtiment X ».

*Expected answer:* `lignes >= 2` — [`XCQ_A3.rq`](../modelet_5/queries/xcq/XCQ_A3.rq)

### $XCQ_{A4}$
Which buildings have no entrance on their outline (within 1 m)?
*Quels bâtiments n'ont aucune entrée sur leur contour (à 1 m près) ?*

*Checks:* L'accès aux bâtiments : un bâtiment sans entrée cartographiée ne peut être ni départ ni arrivée d'un trajet.

*Expected answer:* `informatif` — [`XCQ_A4.rq`](../modelet_5/queries/xcq/XCQ_A4.rq)

### $XCQ_{A5}$
Which areas share the same source (split multipolygons)?
*Quelles zones partagent une même source (multipolygones découpés) ?*

*Checks:* Le découpage des multipolygones (décision du 2026-11-12) : 18 relations OSM, chacune en plusieurs zones (dump OSM du 2026-12-08 ; 15 avec le dump de 2025).

*Expected answer:* `lignes = 18` — [`XCQ_A5.rq`](../modelet_5/queries/xcq/XCQ_A5.rq)

### $XCQ_{A6}$
Does any entity IRI reveal its source?
*Un IRI d'entité révèle-t-il sa source ?*

*Checks:* IRI opaques (décision du 2026-11-11) : UUID v5 sous …/data/environment/, jamais le nom de la source.

*Expected answer:* `ask = faux` — [`XCQ_A6.rq`](../modelet_5/queries/xcq/XCQ_A6.rq)

# Group B — Navigation graph
*Graphe de navigation (D1 : le graphe vit dans le KG)*

### $XCQ_{B1}$
Which edges, vertical links aside, have a zero length?
*Quelles arêtes, hors liaisons verticales, ont une longueur nulle ?*

*Checks:* Le poids du plus court chemin (D1) est la longueur, calculée depuis la géométrie (elle n'est pas stockée). Une liaison verticale (ascenseur, cage d'escalier) a une longueur plane nulle : son poids devra venir d'ailleurs. Six liaisons d'entrée mesurent 8 mm (entrée posée sur le chemin) : positives, donc admises.

*Expected answer:* `lignes = 0` — [`XCQ_B1.rq`](../modelet_5/queries/xcq/XCQ_B1.rq)

### $XCQ_{B2}$
Is the geo:sfTouches relation between edges symmetric?
*La relation geo:sfTouches entre arêtes est-elle symétrique ?*

*Checks:* Un graphe de navigation non orienté : si a touche b, b touche a.

*Expected answer:* `lignes = 0` — [`XCQ_B2.rq`](../modelet_5/queries/xcq/XCQ_B2.rq)

### $XCQ_{B3}$
Which edges have no neighbour?
*Quelles arêtes n'ont aucune voisine ?*

*Checks:* Des arêtes isolées : inutilisables pour un trajet (souvent des erreurs de tracé dans OSM, voir osm-a-corriger.csv).

*Expected answer:* `informatif` — [`XCQ_B3.rq`](../modelet_5/queries/xcq/XCQ_B3.rq)

### $XCQ_{B4}$
How many edges can be reached from a given edge?
*Combien d'arêtes sont atteignables depuis une arête donnée ?*

*Checks:* La connexité du graphe (composante principale à 97 % en 2.6), par fermeture de geo:sfTouches.

*Expected answer:* `?reachable >= 7500` — [`XCQ_B4.rq`](../modelet_5/queries/xcq/XCQ_B4.rq)

### $XCQ_{B5}$
Which edges change floor without being stairs or an elevator?
*Quelles arêtes changent d'étage sans être un escalier ni un ascenseur ?*

*Checks:* La cohérence des étages : seules les liaisons verticales devraient porter plusieurs valeurs de Level.

*Expected answer:* `lignes = 0` — [`XCQ_B5.rq`](../modelet_5/queries/xcq/XCQ_B5.rq)

### $XCQ_{B6}$
Which links are derived, of which kind, and derived from what?
*Quelles liaisons sont déduites, de quel type, et dérivées de quoi ?*

*Checks:* Les liaisons ajoutées en 2.6 (entrées, ascenseurs, cages d'escalier) et leur origine, qui doit exister.

*Expected answer:* `lignes >= 3` ; `?missingOrigins = 0` — [`XCQ_B6.rq`](../modelet_5/queries/xcq/XCQ_B6.rq)

### $XCQ_{B7}$
Which possible waypoints (toilets, vending machines, bins, benches) are passed by no edge?
*Quels points de passage possibles (toilettes, distributeurs, poubelles, bancs) ne sont longés par aucune arête ?*

*Checks:* Les points de passage d'OPALE (décision du 2026-11-12) : un point qu'aucune arête ne longe ne peut pas être visité.

*Expected answer:* `informatif` — [`XCQ_B7.rq`](../modelet_5/queries/xcq/XCQ_B7.rq)

### $XCQ_{B8}$
Which toilet areas are neither crossed by an edge nor contain one?
*Quelles zones de toilettes ne sont ni traversées par une arête ni ne contiennent d'arête ?*

*Checks:* 218 des 231 toilettes sont des zones, que passesBy (vers des points) ne relie pas : comment les atteindre ?

*Expected answer:* `informatif` — [`XCQ_B8.rq`](../modelet_5/queries/xcq/XCQ_B8.rq)

# Group C — Property values and vocabulary
*Valeurs de propriété et vocabulaire*

### $XCQ_{C1}$
What is the distribution of Highway values over the edges?
*Quelle est la distribution des valeurs de Highway sur les arêtes ?*

*Checks:* La lecture d'une propriété d'énumération, base des Conditions sur le type de voie.

*Expected answer:* `lignes >= 5` — [`XCQ_C1.rq`](../modelet_5/queries/xcq/XCQ_C1.rq)

### $XCQ_{C2}$
Which values fall outside the enumeration of their property?
*Quelles valeurs sortent de l'énumération de leur propriété ?*

*Checks:* Les valeurs OSM hors liste, gardées et signalées en avertissement par SHACL : écart accepté en 2.9 (6 couples, 22 valeurs), porté à 44 couples avec le dump OSM du 2026-12-08 (zone élargie aux éléments qui touchent le contour) ; la règle surveille qu'il ne grandisse pas.

*Expected answer:* `lignes <= 44` — [`XCQ_C2.rq`](../modelet_5/queries/xcq/XCQ_C2.rq)

### $XCQ_{C3}$
Which observed properties have no description sheet?
*Quelles propriétés observées n'ont pas de fiche ?*

*Checks:* Les propriétés non curées (valeur gardée en texte, type non vérifié) : fiches à écrire plus tard (décision du 2026-11-12).

*Expected answer:* `informatif` — [`XCQ_C3.rq`](../modelet_5/queries/xcq/XCQ_C3.rq)

### $XCQ_{C4}$
Which numeric values do not carry the unit of their property?
*Quelles valeurs numériques n'ont pas l'unité de leur propriété ?*

*Checks:* La cohérence des unités QUDT entre une valeur (saref:isMeasuredIn) et sa propriété (qudt:applicableUnit).

*Expected answer:* `lignes = 0` — [`XCQ_C4.rq`](../modelet_5/queries/xcq/XCQ_C4.rq)

### $XCQ_{C5}$
Which vocabulary concepts lack a French and an English label?
*Quels concepts du vocabulaire n'ont pas de libellé en français et en anglais ?*

*Checks:* Le vocabulaire doit s'afficher dans les deux langues d'OPALE (propriétés curées, valeurs admises, types d'entité).

*Expected answer:* `lignes = 0` — [`XCQ_C5.rq`](../modelet_5/queries/xcq/XCQ_C5.rq)

### $XCQ_{C6}$
Does any value refer to zero or two properties, or have two validity windows?
*Une valeur se rapporte-t-elle à zéro ou deux propriétés, ou a-t-elle deux fenêtres de validité ?*

*Checks:* RCQ_3 et RCQ_4, ajoutées à la TBox le 2026-11-12.

*Expected answer:* `ask = faux` — [`XCQ_C6.rq`](../modelet_5/queries/xcq/XCQ_C6.rq)

# Group D — Time and context
*Temps et contexte dynamique*

### $XCQ_{D1}$
Which values of an entity are valid at a given instant (values without a window included)?
*Quelles valeurs d'une entité sont valides à un instant donné (valeurs sans fenêtre comprises) ?*

*Checks:* Le motif temporel commun : une valeur sans fenêtre est éternelle (commentaire de hasTemporalValidity), une fenêtre se lit [début, fin[. Ici une zone de pollen le 27 avril 2026 à midi.

*Expected answer:* `lignes = 2` — [`XCQ_D1.rq`](../modelet_5/queries/xcq/XCQ_D1.rq)

### $XCQ_{D2}$
Do validity windows overlap for the same entity and property?
*Des fenêtres de validité se chevauchent-elles pour une même entité et une même propriété ?*

*Checks:* À un instant donné, une propriété d'une entité n'a qu'une valeur (série météo horaire, fenêtres de pollen).

*Expected answer:* `lignes = 0` — [`XCQ_D2.rq`](../modelet_5/queries/xcq/XCQ_D2.rq)

### $XCQ_{D3}$
Which values apply to a given edge at a given instant, its own and those of the context areas it crosses?
*Quelles valeurs s'appliquent à une arête donnée à un instant donné, les siennes et celles des zones de contexte qu'elle traverse ?*

*Checks:* Ce que le calcul de coût lira pour une arête : ses valeurs éternelles et la météo de l'heure (7 juin 2026, 14 h).

*Expected answer:* `lignes >= 9` — [`XCQ_D3.rq`](../modelet_5/queries/xcq/XCQ_D3.rq)

### $XCQ_{D4}$
Which period does the weather series cover, and does it have gaps?
*Quelle période couvre la série météo, et a-t-elle des trous ?*

*Checks:* Une série horaire continue : chaque fin de fenêtre est le début de la suivante (sauf la dernière).

*Expected answer:* `?gaps = 0` ; `?values = 96` — [`XCQ_D4.rq`](../modelet_5/queries/xcq/XCQ_D4.rq)

### $XCQ_{D5}$
Which edges cross a pollen area with an intensity above 0.5 on 20 April 2026?
*Quelles arêtes traversent une zone de pollen d'intensité supérieure à 0,5 le 20 avril 2026 ?*

*Checks:* VCQ_06 généralisée à un seuil : fenêtres valides ce jour-là (fin exclue) et liens arête → zone de 2.7.

*Expected answer:* `lignes = 2` — [`XCQ_D5.rq`](../modelet_5/queries/xcq/XCQ_D5.rq)

### $XCQ_{D6}$
Are the context links of the graph exactly those defined by the published rule?
*Les liens de contexte du graphe sont-ils exactement ceux que définit la règle publiée ?*

*Checks:* rules/context-links.rq (geof:relate en T********) contre les piirrite:isContextualisedBy matérialisés par context.py, dans les deux sens.

*Expected answer:* `lignes = 0` — [`XCQ_D6.rq`](../modelet_5/queries/xcq/XCQ_D6.rq)

# Group E — Requirements and shared Conditions
*Exigences et Conditions partagées (jeu d’essai)*

### $XCQ_{E1}$
Which atomic conditions, on which properties, make up the tree of a requirement?
*Quelles conditions atomiques, et sur quelles propriétés, composent l'arbre d'une exigence ?*

*Checks:* La descente dans l'arbre d'une Condition partagée jusqu'aux feuilles (exigence « sans escalier » du profil A).

*Expected answer:* `lignes = 2` — [`XCQ_E1.rq`](../modelet_5/queries/xcq/XCQ_E1.rq)

### $XCQ_{E2}$
Which shared Conditions are used by at least two requirements?
*Quelles Conditions partagées servent à au moins deux exigences ?*

*Checks:* L'intérêt du découplage profils / Conditions : une Condition écrite une fois, reprise par plusieurs profils.

*Expected answer:* `lignes = 6` — [`XCQ_E2.rq`](../modelet_5/queries/xcq/XCQ_E2.rq)

### $XCQ_{E3}$
Which shared Conditions are used by no requirement?
*Quelles Conditions partagées ne servent à aucune exigence ?*

*Checks:* Les Conditions gérées comme entités à part entière : repérer les orphelines (le jeu d'essai en a une, gravel).

*Expected answer:* `lignes = 1` — [`XCQ_E3.rq`](../modelet_5/queries/xcq/XCQ_E3.rq)

### $XCQ_{E4}$
Which requirements are mandatory (importance INF)?
*Quelles exigences sont obligatoires (importance INF) ?*

*Checks:* L'importance INF, admise par la TBox depuis le 2026-11-12 : une arête qui l'enfreint est interdite.

*Expected answer:* `lignes = 2` — [`XCQ_E4.rq`](../modelet_5/queries/xcq/XCQ_E4.rq)

### $XCQ_{E5}$
Which properties targeted by a condition are never observed in the environment?
*Quelles propriétés visées par une condition ne sont jamais observées dans l'environnement ?*

*Checks:* Une seule couche de propriétés : une condition ne vise qu'une propriété observée (décision 2.3).

*Expected answer:* `lignes = 0` — [`XCQ_E5.rq`](../modelet_5/queries/xcq/XCQ_E5.rq)

### $XCQ_{E6}$
Which conditions are incompatible with their target property?
*Quelles conditions sont incompatibles avec la propriété visée ?*

*Checks:* Valeur exigée hors énumération, opérateur d'ordre sur un texte, ou propriété à unité comparée à un texte.

*Expected answer:* `lignes = 0` — [`XCQ_E6.rq`](../modelet_5/queries/xcq/XCQ_E6.rq)

### $XCQ_{E7}$
Which composed conditions have a number of operands contrary to their operator?
*Quelles conditions composées ont un nombre d'opérandes contraire à leur opérateur ?*

*Checks:* NOT a un opérande, AND et OR deux (la TBox admet 1 ou 2 sans les distinguer).

*Expected answer:* `lignes = 0` — [`XCQ_E7.rq`](../modelet_5/queries/xcq/XCQ_E7.rq)

### $XCQ_{E8}$
Which profiles share at least one Condition with a given profile?
*Quels profils partagent au moins une Condition avec un profil donné ?*

*Checks:* La proximité entre profils, par les Conditions partagées (profil A).

*Expected answer:* `lignes = 1` — [`XCQ_E8.rq`](../modelet_5/queries/xcq/XCQ_E8.rq)

### $XCQ_{E9}$
Which required values are not in the canonical unit of their target property?
*Quelles valeurs exigées ne sont pas dans l'unité canonique de leur propriété cible ?*

*Checks:* hypothèse d'unités de la TBox (piirrite:RequiredValue) : une valeur exigée quantitative porte saref:isMeasuredIn, égale au qudt:applicableUnit de la propriété visée (ou unit:M pour un facteur de distance), si bien que la comparaison à la valeur observée est directe.

*Expected answer:* `lignes = 0` — [`XCQ_E9.rq`](../modelet_5/queries/xcq/XCQ_E9.rq)

# Group F — Matching requirements with the environment
*Rencontre exigences × environnement (compilateur)*

### $XCQ_{F1}$
Which edges satisfy a given atomic condition?
*Quelles arêtes satisfont une condition atomique donnée ?*

*Checks:* L'évaluation d'une feuille, quel que soit son opérateur (ici « voie en escalier » : 103 arêtes avec le dump OSM du 2026-12-08, 75 avec celui de 2025).

*Expected answer:* `?edges = 103` — [`XCQ_F1.rq`](../modelet_5/queries/xcq/XCQ_F1.rq)

### $XCQ_{F2}$
Which edges satisfy a full tree, NOT(OR(steps way, indoor stairs))?
*Quelles arêtes satisfont un arbre complet, NOT(OR(voie en escalier, escalier intérieur)) ?*

*Checks:* Ce que le compilateur (étape 4) générera pour un arbre. Monde ouvert : une arête sans valeur pour la propriété visée satisfait le NOT (à trancher pour le compilateur).

*Expected answer:* `?satisfying = 7823` — [`XCQ_F2.rq`](../modelet_5/queries/xcq/XCQ_F2.rq)

### $XCQ_{F3}$
For a profile, which edges break a mandatory requirement?
*Pour un profil, quelles arêtes enfreignent une exigence obligatoire ?*

*Checks:* Les arêtes interdites (importance INF) du profil A : celles où « escalier » est vrai, complément de XCQ_F2.

*Expected answer:* `?forbidden = 273` — [`XCQ_F3.rq`](../modelet_5/queries/xcq/XCQ_F3.rq)

### $XCQ_{F4}$
Does a condition on a context area apply to the edges crossing it?
*Une condition sur une zone de contexte s'applique-t-elle aux arêtes qui la traversent ?*

*Checks:* « Peu de pollen » (profil B, obligatoire) le 20 avril 2026 : zones où elle est fausse et arêtes concernées, par les valeurs héritées (chemin piirrite:isContextualisedBy/saref:hasPropertyValue).

*Expected answer:* `lignes = 2` — [`XCQ_F4.rq`](../modelet_5/queries/xcq/XCQ_F4.rq)

### $XCQ_{F5}$
With a distance factor, which benches are less than 50 m from a given edge?
*Avec un facteur de distance, quels bancs sont à moins de 50 m d'une arête donnée ?*

*Checks:* Le facteur de distance « à vol d'oiseau » de « banc à proximité » (50 GREATER_THAN distance), par geof:distance.

*Expected answer:* `lignes >= 1` — [`XCQ_F5.rq`](../modelet_5/queries/xcq/XCQ_F5.rq)

# Group G — Provenance and metadata
*Provenance et métadonnées*

### $XCQ_{G1}$
Under which licence is each entity published?
*Sous quelle licence chaque entité est-elle publiée ?*

*Checks:* La licence est portée par le graphe nommé (graph/environment : ODbL, car il contient des données OSM).

*Expected answer:* `lignes = 1` ; `?licence = <https://opendatacommons.org/licenses/odbl/1-0/>` — [`XCQ_G1.rq`](../modelet_5/queries/xcq/XCQ_G1.rq)

### $XCQ_{G2}$
Which datasets are not fully described (French and English titles, description, licence)?
*Quels jeux de données ne sont pas entièrement décrits (titres FR et EN, description, licence) ?*

*Checks:* Les métadonnées DCAT de chaque source et du vocabulaire.

*Expected answer:* `lignes = 0` — [`XCQ_G2.rq`](../modelet_5/queries/xcq/XCQ_G2.rq)

### $XCQ_{G3}$
When was each dataset last modified, and generated?
*Quelle est la date de la dernière modification de chaque jeu de données, et de sa génération ?*

*Checks:* La fraîcheur des sources (dump OSM figé, D2) et la date d'assemblage.

*Expected answer:* `lignes >= 4` — [`XCQ_G3.rq`](../modelet_5/queries/xcq/XCQ_G3.rq)

### $XCQ_{G4}$
Which entities have several sources?
*Quelles entités ont plusieurs sources ?*

*Checks:* Une seule source par entité aujourd'hui ; prépare l'arrivée de sources par API (D2).

*Expected answer:* `lignes = 0` — [`XCQ_G4.rq`](../modelet_5/queries/xcq/XCQ_G4.rq)
