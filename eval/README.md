# Evaluation of PIIRRITE

Evaluation protocol of the PIIRRITE ontology (evaluated version: **1.1.0**). This folder holds the framework, the
plan, and the scripts and settings that make the measurements reproducible.

| Path | Content |
|---|---|
| `README.md` | this file: approach, quality requirements, plan by phases |
| `ontoclean/` | OntoClean meta-properties (tags per annotator) and script checking the constraints |
| `llm-judge/` | frozen protocol of the additional LLM judge for the competency questions |

## 1. Approach: from needs to tools

The quality of an ontology is its fitness for the intended use (Wilson et al., *A Conceptual Model for Ontology
Quality Assessment: A Systematic Review*, Semantic Web Journal, manuscript 3003). We therefore do not start from the
available tools, but from the needs of Opaline and of routing, in this order:

1. **needs**: what Opaline and the route engine expect from PIIRRITE;
2. **quality requirements** (QR): what the ontology must guarantee to meet them;
3. quality **characteristics**: the common vocabulary of the literature, grouped into four aspects;
4. **measures**: what can be counted or observed;
5. **methods and tools**: how the measure is obtained.

The step from requirements to measures follows **GQM** and its adaptation to ontologies, **ROMEO**:

- **GQM** (*Goal–Question–Metric*; Basili, Caldiera & Rombach, 1994, *Encyclopedia of Software Engineering*) comes
  from software engineering. A **goal** is set (object, purpose, quality focus, viewpoint of the stakeholders,
  context), it is broken down into **questions** that say when the goal is reached, and each question gets
  **metrics** that answer it. Nothing is measured that does not answer a question, and no question is asked that does
  not serve a goal.
- **ROMEO** (*Requirements-Oriented Methodology for Evaluating Ontologies*; Yu, Thom & Tam, 2009, *Information
  Systems* 34(8)) transposes GQM to ontologies. The **roles** of the ontology in the application are identified first,
  **requirements on the ontology** are drawn from them, then **questions**, then **measures** tied to known evaluation
  criteria. Wilson et al. use it to go from an extrinsic requirement ("provide correct answers") to intrinsic
  characteristics (internal and external consistency).

Here, the GQM **goals** are the quality requirements QR1 to QR13, each tied to a ROMEO **role** of PIIRRITE and broken
down into a **question** (in the first column of the table).

### The roles of PIIRRITE in Opaline (ROMEO, step 1)

- **R-A Schema of user requirements**: express the requirements of a user (`UserProfile → Requirement`, importance,
  flexibility, shared Condition), in a language of conditions evaluated on the environment, and describe the graphs
  that carry them (`graph/rules`, `graph/profiles`, `graph/templates`).
- **R-B Schema of the environment graph**: describe the navigation graph, the entities and their observed, typed and
  dated values (`graph/environment`).
- **R-C Basis of the *matching***: let the router compute the mismatch Σ importance × Ā of each edge, with no input
  other than the two graphs.
- **R-D Published resource**: be findable, understandable, reusable and extensible outside Opaline.

### The four aspects (Wilson et al.)

- **Intrinsic structural**: the ontology alone, independently of the domain (language, structure, logic).
  *Verification*: is it well built?
- **Intrinsic domain**: the ontology confronted with domain knowledge (coverage, faithfulness, clarity).
- **Extrinsic domain**: the ontology within the system, from the domain's point of view (correct and complete
  answers). *Validation*: is it the right ontology?
- **Extrinsic application**: the ontology within the system, from the application's point of view (efficiency,
  adaptability).
- Characteristics taken from ISO/IEC 25012 are added (availability, accessibility, credibility, currentness).

Wilson et al. do not separate the TBox from the ABox. We do: QR6 and QR10 concern the instantiated graphs
(environment, rules and profiles: data quality), the others concern the ontology.

## 2. Quality requirements for Opaline and routing (phase 0)

The acceptance thresholds ("met if…") are to be set with the user before the measurements: a threshold set
afterwards is not a criterion.

| Quality requirement for Opaline and routing (role; GQM question) | Characteristics | Aspect | Measures | Methods & tools |
|---|---|---|---|---|
| **QR1** Every requirement of an Opaline user can be expressed as a `Requirement` (importance, flexibility, condition on observed properties). *R-A; Q: can each requirement of the Opaline catalogue, and each accessibility factor of external sources, be expressed?* | Functional completeness; coverage | Extrinsic domain; intrinsic domain | Share of the catalogue requirements that can be expressed; share of external factors that can be expressed (yes / partly / no) | Mapping table catalogue → shared Conditions; list of external factors; XCQs of group E |
| **QR2** The graph describes everything routing needs: edges with two ends, computable length, typed values and units, dated context. *R-B; Q: do the CQs on the environment have a query and a conforming answer?* | Functional completeness; correctness | Extrinsic domain | Implemented CQs / CQs; answers conforming to the expected one / CQs; EKAW classification (CQ verification, inference, error provocation) | SPARQL queries with expected answer (`validation.py`, pyoxigraph, Fuseki); additional LLM judge (`llm-judge/`) |
| **QR3** A Condition has only one possible evaluation: closed operators and distance types, fixed number of operands, canonical units. *R-C; Q: do two readers of the same profile compute the same mismatch?* | Internal consistency; compliance | Intrinsic structural | Closure axioms present (`oneOf`, `AllDifferent`, cardinalities); faulty cases caught / faulty cases; mutation score | Reasoners; SHACL and `conditions-ko` test sets; mutation testing of the TBox |
| **QR4** No logical contradiction, neither in the TBox, nor with the reused ontologies, nor with the data. *R-B, R-C; Q: is the union consistent, is a class unsatisfiable, does an unwanted entailment appear?* | Internal consistency | Intrinsic structural | Consistency (yes/no); unsatisfiable classes; new entailments (wanted / unwanted) | HermiT and JFact through ROBOT (`reason`, `diff`), on the TBox + closure of the imports, then with the ABox |
| **QR5** The ontology complies with its languages and with good practices. *R-D; Q: are the files valid, is the ontology in OWL 2 DL, are critical pitfalls left?* | Compliance; complexity (recorded, not judged) | Intrinsic structural | RDF and SPARQL syntax errors; OWL 2 DL profile violations; OOPS! pitfalls by importance (fixed / accepted / false positive); DL expressivity, metrics | `riot --validate`, `qparse`, `robot validate-profile`, `robot measure`, OOPS! (41 pitfalls) |
| **QR6** Every piece of data in the graphs is reliable. Environment: type, unit, geometry, provenance, date. Rules and profiles: well-formed Conditions and Requirements, compiled profiles conforming. *R-A, R-B; Q: do the data of `graph/environment`, `graph/rules` and `graph/profiles` comply with the shapes, and is the origin of each value known?* | Correctness, completeness, credibility, currentness (data) | Intrinsic domain (data); ISO/IEC 25012 | SHACL violations per graph, per shape and per component (model / OSM source / OPALE compiler); shape coverage; sourced and dated entities | pySHACL (`none` and `rdfs` regimes) on the ABox and on `graph/rules` and `graph/profiles` exported from Fuseki (locally, never committed); XCQs of group G; Zaveri dimensions |
| **QR7** The ontology is faithful to the domain and to the standards it reuses. *R-D; Q: does the taxonomy tell types from roles apart, and are the patterns of GeoSPARQL, SAREF, QUDT, OWL-Time and SKOS respected?* | External consistency; modularity | Intrinsic domain | Violations of the OntoClean constraints; inter-annotator agreement (κ); compliance per standard; ratio of reused / introduced terms | OntoClean (`ontoclean/`, three annotators); compliance table; reuse table |
| **QR8** Other teams understand it, without redundancy. *R-D; Q: does each term have an FR and EN label and definition, without duplicate or conflict?* | Understandability; conciseness; clarity | Intrinsic domain; extrinsic domain | Terms with FR/EN label and definition; label conflicts; pitfalls P08, P20, P22, P32; qSKOS issues; disagreements of the review | Annotation script; OOPS!; qSKOS (GoT, `values.ttl`); protocol-based review by the thesis supervisors |
| **QR9** Routing queries run in a time compatible with interactive route computation. *R-C; Q: how long do the CQs and the reasoning take, and how does this evolve with size?* | Efficiency | Extrinsic application | Median time per CQ (cold, warm; spatial / non-spatial); classification time per reasoner; curve at 1, 10 and 100 % of the dump | Fuseki 5.6.0 and pyoxigraph; ROBOT; Geographica micro/macro protocol |
| **QR10** Degraded data is flagged, never used silently. *R-A, R-C; Q: are a missing geometry, a missing unit, a value outside the vocabulary, an ill-formed Requirement or Condition caught, and does a query fail rather than answer wrongly?* | Correctness (robustness to degraded data) | Extrinsic application | Degraded sets caught / degraded sets (environment, profiles); silent wrong answers | Degraded test sets of the environment and of profiles (ill-formed profiles injected into a local store, never into Fuseki); SHACL; queries |
| **QR11** It can be extended to new sources and new uses without changing the model. *R-D; Q: what does adding a factor or a use case cost, and does nothing regress?* | Adaptability | Extrinsic application | Classes, properties and tests added or changed; non-regression (matrix tests × modelets); integrated use cases | Extension exercise; BoT × modelets matrix (SAMOD); other use cases (phase 7) |
| **QR12** It is findable, accessible, citable and reusable. *R-D; Q: does the IRI resolve, are the licence and metadata declared, is the version archived?* | Availability; accessibility; credibility | ISO/IEC 25012 | FOOPS! results per category F, A, I, R; content negotiation (Turtle, HTML, class IRI); licence; DOI | FOOPS!; `curl` on w3id; WIDOCO; Zenodo |
| **QR13** The CQs are relevant and traceable. *R-A, R-B; Q: does each CQ go back to a need and down to an axiom and a test?* | Relevance | Extrinsic domain | Traced CQs (need → CQ → axiom → test); archetypes covered; agreement LLM judge / tests / human (κ) | Traceability matrix; archetypes of Ren et al. and of Keet; LLM judge (`llm-judge/`) |

Characteristics of Wilson et al. without a requirement of their own: **complexity** is recorded in QR5 to describe
the ontology, not to judge it; **recoverability** and **volatility** belong to maintenance (Git and Zenodo
versions), described in QR12.

## 3. Plan by phases

Each step names the requirement it serves. The measurements concern a tagged candidate version (`v1.1.0-rc.N`); we
fix, measure again, then `run_all.py` replays everything on the final tag.

| Phase | Steps | Requirements |
|---|---|---|
| **0 Quality requirements for Opaline** | roles, requirements, questions, acceptance thresholds (this file) | all |
| **1 Freeze and make reproducible** | tag `v1.1.0-rc.N`; `eval/` with one script per step, one JSON report per step linked to the commit, `run_all.py`; record of the environment | all (repeatability) |
| **2 Formal verification** | language compliance (`riot`, `qparse`, OWL 2 DL profile); consistency and coherence (2 configurations, the others for diagnosis); non-interference with the imports; expressivity; OOPS!; OntoClean | QR3, QR4, QR5, QR7 |
| **3 Validation through CQs** | EKAW classification; inference verification; coverage CQ → SPARQL and inference regime; BoT × modelets matrix; archetypes and traceability; additional LLM judge; mutation testing | QR1, QR2, QR3, QR11, QR13 |
| **4 Quality of the instantiation** | SHACL with an explicit regime, on the ABox and on `graph/rules` and `graph/profiles`; shape tests (neither false positive nor false negative); shape coverage; qSKOS; provenance | QR6, QR8 |
| **5 Interoperability and FAIR** | compliance with standards; reuse and ratio; FOOPS!, content negotiation, WIDOCO, WebVOWL, maintenance plan | QR7, QR12 |
| **6 Performance and robustness** | cost of reasoning; CQ times; scaling; degraded data (environment and profiles); then router queries | QR9, QR10 |
| **7 Reusability** | other use cases; integrability; measured gains | QR11 |
| **Human review** (in parallel, from the end of phase 2) | protocol-based review by the thesis supervisors; questionnaire to practitioners (to be decided) | QR7, QR8 |

Coverage with respect to OSM tags is postponed as long as the graph contains almost only OSM; its absence is listed
among the limits.
