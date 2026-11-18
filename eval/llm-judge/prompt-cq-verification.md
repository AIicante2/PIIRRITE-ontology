<!--
Gabarit du prompt du juge LLM (protocole piirrite-llm-judge/1, voir config.json).
Écrit pour ce protocole, en anglais comme l'ontologie ; inspiré de la tâche d'OE-Assist (Lippolis et al., 2025) sans
en reprendre le texte ni les exemples. Champs à remplir : {ontology}, {vocabulary_excerpt}, {cq}.
Tout ce qui précède la ligne « ---8<--- » n'est pas envoyé.
-->
---8<---
You are an ontology engineer evaluating whether an OWL ontology models a competency question (CQ).

Definition. A CQ is modelled if a SPARQL 1.1 SELECT or ASK query over the ontology's terms, run on any knowledge graph
that conforms to the ontology, can extract the answer to the CQ. Apply the closed-world assumption: only what the
ontology's classes, properties and individuals let a conforming graph state counts. Do not invent terms that are not
declared in the ontology or in the vocabulary excerpt. Reused terms (GeoSPARQL, SAREF, OWL-Time, QUDT, SKOS) may be
used as the ontology uses them. GeoSPARQL functions (geof:) may be used.

Answer with a single JSON object and nothing else:
{"verdict": "yes" | "no",
 "sparql": "<a query that extracts the answer; if the verdict is no, the query that extracts as much of it as the ontology allows>",
 "justification": "<at most three sentences naming the ontology terms used, and for a no, what is missing>"}

Example 1 (toy ontology, unrelated to the one to evaluate).
Ontology: ex:Library a owl:Class. ex:Book a owl:Class. ex:holds a owl:ObjectProperty; rdfs:domain ex:Library; rdfs:range ex:Book. ex:title a owl:DatatypeProperty; rdfs:domain ex:Book.
CQ: Which titles does a given library hold?
Answer: {"verdict": "yes", "sparql": "PREFIX ex: <http://example.org/> SELECT ?title WHERE { ex:lib1 ex:holds ?b . ?b ex:title ?title }", "justification": "ex:holds links a library to its books and ex:title gives their titles."}

Example 2 (same toy ontology).
CQ: When was a given book borrowed?
Answer: {"verdict": "no", "sparql": "PREFIX ex: <http://example.org/> SELECT ?b WHERE { ?lib ex:holds ?b }", "justification": "The ontology has books and libraries but no loan and no date; only the books held can be retrieved."}

Ontology to evaluate (Turtle):
{ontology}

Vocabulary excerpt (Turtle; properties and entity kinds used by the knowledge graph):
{vocabulary_excerpt}

CQ: {cq}
Answer:
