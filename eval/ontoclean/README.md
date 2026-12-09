# OntoClean

Phase 2 of the protocol, quality requirement QR7: check that the PIIRRITE taxonomy does not confuse types and roles,
entities and values.

## Meta-properties (Guarino & Welty)

| Meta-property | Values | Question to ask for a class φ |
|---|---|---|
| Rigidity R | +R rigid, -R semi-rigid, ~R anti-rigid | Can an instance of φ stop being one without ceasing to exist? Never: +R. Always possible: ~R. For some instances only: -R |
| Identity I | +I, -I | Does φ provide (or inherit) a criterion to tell whether two instances are the same? |
| Unity U | +U, -U, ~U | Is each instance a whole, unified by a same relation (+U)? is none (~U)? neither (-U)? |
| Dependence D | +D, -D | Can an instance of φ not exist without an instance of another class, which is neither a part nor a constituent of it? |

## Protocol

1. **A1** (the assistant of the evaluation session) tags every class, with a confidence and a justification per
   class: `tags-A1.csv`.
2. **A2** (the author of the ontology) checks and corrects by hand: `tags-A2.csv`.
3. **A3**, an independent session that has seen neither `tags-A1.csv` nor `tags-A2.csv`, tags blind, with only the
   instructions below: `tags-A3.csv`.
4. The script checks each file and measures agreement (Cohen's κ per meta-property):

   ```
   python eval/ontoclean/check_ontoclean.py eval/ontoclean/tags-A1.csv eval/ontoclean/tags-A2.csv eval/ontoclean/tags-A3.csv --json eval/ontoclean/report.json
   ```

5. Disagreements are logged then resolved; the initial disagreement rate is reported, and the final tags are those
   of the author of the ontology.

Raw agreement is always reported next to κ: when one value dominates (almost every class is +R), a single
disagreement brings κ down to 0 while 16 tags out of 17 match (κ paradox, Feinstein & Cicchetti, 1990).

What the script checks: completeness and form of the tags; the subsumption constraints C1 to C5 (anti-rigidity,
identity, unity, anti-unity, dependence carried downwards); sortal individuation (warning); inter-annotator
agreement. What it does not check: that two identity or unity criteria are *the same*, sortal expandability (it
requires the history of the instances), and the correctness of the tags themselves, which remains a judgement.

## Instructions for annotator A3 (to be passed on as is)

> You tag the classes of the PIIRRITE ontology according to OntoClean (Guarino & Welty), without looking at any other
> tag file of the repository (`eval/ontoclean/tags-*.csv`). Read `modelet_5/TBox.ttl` (definitions, comments, axioms)
> and, for the two imported classes, the definition of GeoSPARQL (`geo:Feature`) and of SAREF 4
> (`saref:FeatureOfInterest`). For each of the following 17 classes: `geo:Feature`, `saref:FeatureOfInterest`,
> `piirrite:PointOfInterest`, `piirrite:PolylineOfInterest`, `piirrite:AreaOfInterest`, `piirrite:NavigablePath`,
> `piirrite:UserProfile`, `piirrite:Requirement`, `piirrite:Condition`, `piirrite:AtomicCondition`,
> `piirrite:ComposedCondition`, `piirrite:DistanceFactor`, `piirrite:RequiredValue`, `piirrite:Operator`,
> `piirrite:ComparisonOperator`, `piirrite:LogicalOperator`, `piirrite:DistanceType`, assign R (+R, -R, ~R),
> I (+I, -I), U (+U, -U, ~U) and D (+D, -D), a confidence (high, medium, low) and a justification of one or two
> sentences, based on the meaning intended by the TBox, not on the names alone. Write the result to
> `eval/ontoclean/tags-A3.csv`, with the header `class,R,I,U,D,confidence,justification` and the classes as CURIEs
> (`piirrite:Requirement`, `geo:Feature`…). Do not correct anything in the ontology.
