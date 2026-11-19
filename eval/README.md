# Évaluation de PIIRRITE

Protocole d'évaluation de l'ontologie PIIRRITE (version évaluée : **1.1.0**), préparé pour le sous-chapitre
d'évaluation de la thèse. Ce dossier contient le cadre, le plan, et les scripts et réglages qui rendent les mesures
reproductibles.

| Chemin | Contenu |
|---|---|
| `README.md` | ce fichier : démarche, exigences de qualité, plan par phases |
| `ontoclean/` | méta-propriétés OntoClean (tags par annotateur) et script de contrôle des contraintes |
| `llm-judge/` | protocole figé du juge LLM supplémentaire pour les questions de compétence |

## 1. Démarche : des besoins aux outils

La qualité d'une ontologie est son adéquation à l'usage visé (Wilson et al., *A Conceptual Model for Ontology
Quality Assessment: A Systematic Review*, Semantic Web Journal, manuscrit 3003). On ne part donc pas des outils
disponibles, mais des besoins d'Opaline et du routage, dans cet ordre :

1. **besoins** : ce qu'Opaline et le moteur d'itinéraires attendent de PIIRRITE ;
2. **exigences de qualité** (QR) : ce que l'ontologie doit garantir pour y répondre ;
3. **caractéristiques** de qualité : le vocabulaire commun de la littérature, rangé en quatre aspects ;
4. **mesures** : ce qui se compte ou se constate ;
5. **méthodes et outils** : comment on obtient la mesure.

Le passage des exigences aux mesures suit **GQM** et sa déclinaison pour les ontologies, **ROMEO** :

- **GQM** (*Goal–Question–Metric* ; Basili, Caldiera & Rombach, 1994, *Encyclopedia of Software Engineering*) vient
  du génie logiciel. On fixe un **but** (objet, intention, point de vue qualité, point de vue des acteurs, contexte),
  on le décline en **questions** qui disent quand le but est atteint, et chaque question reçoit des **métriques** qui
  y répondent. Rien n'est mesuré qui ne réponde à une question, et aucune question n'est posée qui ne serve un but.
- **ROMEO** (*Requirements-Oriented Methodology for Evaluating Ontologies* ; Yu, Thom & Tam, 2009, *Information
  Systems* 34(8)) transpose GQM aux ontologies. On identifie d'abord les **rôles** de l'ontologie dans l'application,
  on en tire des **exigences sur l'ontologie**, puis des **questions**, puis des **mesures** rattachées aux critères
  d'évaluation connus. Wilson et al. l'utilisent pour passer d'une exigence extrinsèque (« fournir des réponses
  correctes ») à des caractéristiques intrinsèques (cohérence interne et externe).

Ici, les **buts** GQM sont les exigences de qualité QR1 à QR13, chacune rattachée à un **rôle** ROMEO de PIIRRITE et
déclinée en une **question** (dans la première colonne du tableau).

### Les rôles de PIIRRITE dans Opaline (ROMEO, étape 1)

- **R-A Schéma des exigences des utilisateurs** : exprimer les contraintes d'un utilisateur (`UserProfile →
  Requirement`, importance, flexibilité, Condition partagée), dans un langage de conditions évaluées sur
  l'environnement, et décrire les graphes qui les portent (`graph/rules`, `graph/profiles`, `graph/templates`).
- **R-B Schéma du graphe de l'environnement** : décrire le graphe de navigation, les entités et leurs valeurs
  observées, typées et datées (`graph/environment`).
- **R-C Base du *matching*** : permettre au routeur de calculer l'inadéquation Σ importance × Ā de chaque arête, sans
  autre entrée que les deux graphes.
- **R-D Ressource publiée** : être trouvable, compréhensible, réutilisable et extensible hors d'Opaline.

### Les quatre aspects (Wilson et al.)

- **Structurel intrinsèque** : l'ontologie seule, indépendamment du domaine (langage, structure, logique).
  *Vérification* : est-elle bien construite ?
- **Domaine intrinsèque** : l'ontologie confrontée au savoir du domaine (couverture, fidélité, clarté).
- **Domaine extrinsèque** : l'ontologie dans le système, du point de vue du domaine (réponses justes et complètes).
  *Validation* : est-ce la bonne ontologie ?
- **Application extrinsèque** : l'ontologie dans le système, du point de vue de l'application (efficacité,
  adaptabilité).
- S'y ajoutent des caractéristiques reprises d'ISO/IEC 25012 (disponibilité, accessibilité, crédibilité, actualité).

Wilson et al. ne séparent pas la TBox de l'ABox. Nous si : QR6 et QR10 portent sur les graphes instanciés
(environnement, règles et profils : qualité des données), les autres sur l'ontologie.

## 2. Exigences de qualité pour Opaline et le routage (phase 0)

Les seuils d'acceptation (« atteint si… ») sont à fixer avec l'utilisateur avant les mesures : un seuil fixé après
coup n'est pas un critère.

| Exigence de qualité pour Opaline et le routage (rôle ; question GQM) | Caractéristiques | Aspect | Mesures | Méthodes & outils |
|---|---|---|---|---|
| **QR1** Toute contrainte d'un utilisateur d'Opaline s'exprime comme une `Requirement` (importance, flexibilité, condition sur des propriétés observées). *R-A ; Q : chaque contrainte du catalogue d'Opaline, et chaque facteur d'accessibilité des sources externes, est-il exprimable ?* | Complétude fonctionnelle ; couverture | Domaine extrinsèque ; domaine intrinsèque | Part des contraintes du catalogue exprimables ; part des facteurs externes exprimables (oui / partiellement / non) | Table de correspondance catalogue → Conditions partagées ; liste de facteurs externes (T11) ; XCQ du groupe E |
| **QR2** Le graphe décrit tout ce dont le routage a besoin : arêtes à deux extrémités, longueur calculable, valeurs typées et unités, contexte daté. *R-B ; Q : les CQ sur l'environnement ont-elles une requête et une réponse conforme ?* | Complétude fonctionnelle ; exactitude | Domaine extrinsèque | CQ implémentées / CQ ; réponses conformes à l'attendu / CQ ; classement EKAW (vérification de CQ, d'inférence, provocation d'erreur) | Requêtes SPARQL avec réponse attendue (`validation.py`, pyoxigraph, Fuseki) ; juge LLM supplémentaire (`llm-judge/`) |
| **QR3** Une Condition n'a qu'une évaluation possible : opérateurs et types de distance fermés, opérandes en nombre fixé, unités canoniques. *R-C ; Q : deux lecteurs du même profil calculent-ils la même inadéquation ?* | Cohérence interne ; conformité | Structurel intrinsèque | Axiomes de fermeture présents (`oneOf`, `AllDifferent`, cardinalités) ; cas fautifs repérés / cas fautifs ; score de mutation | Raisonneurs ; SHACL et jeux d'essai `conditions-ko` ; mutation testing de la TBox |
| **QR4** Aucune contradiction logique, ni dans la TBox, ni avec les ontologies réutilisées, ni avec les données. *R-B, R-C ; Q : l'union est-elle consistante, une classe est-elle insatisfiable, un entailment non voulu apparaît-il ?* | Cohérence interne | Structurel intrinsèque | Consistance (oui/non) ; classes insatisfiables ; entailments nouveaux (voulus / non voulus) | HermiT et JFact via ROBOT (`reason`, `diff`), sur TBox + clôture des imports, puis avec l'ABox |
| **QR5** L'ontologie respecte ses langages et les bonnes pratiques. *R-D ; Q : les fichiers sont-ils valides, l'ontologie est-elle en OWL 2 DL, reste-t-il des pièges critiques ?* | Conformité ; complexité (relevée, non jugée) | Structurel intrinsèque | Erreurs de syntaxe RDF et SPARQL ; violations du profil OWL 2 DL ; pièges OOPS! par importance (corrigé / accepté / faux positif) ; expressivité DL, métriques | `riot --validate`, `qparse`, `robot validate-profile`, `robot measure`, OOPS! (41 pièges) |
| **QR6** Chaque donnée des graphes est fiable. Environnement : type, unité, géométrie, provenance, date. Règles et profils : Conditions et Requirements bien formées, profils compilés conformes. *R-A, R-B ; Q : les données de `graph/environment`, `graph/rules` et `graph/profiles` respectent-elles les formes, et sait-on d'où vient chaque valeur ?* | Exactitude, complétude, crédibilité, actualité (données) | Domaine intrinsèque (données) ; ISO/IEC 25012 | Violations SHACL par graphe, par forme et par composant (modèle / source OSM / compilateur d'OPALE) ; couverture des formes ; entités sourcées et datées | pySHACL (régimes `none` et `rdfs`) sur l'ABox et sur `graph/rules` et `graph/profiles` exportés de Fuseki (en local, jamais commités) ; XCQ du groupe G ; dimensions de Zaveri |
| **QR7** L'ontologie est fidèle au domaine et aux standards qu'elle réutilise. *R-D ; Q : la taxonomie distingue-t-elle types et rôles, et les patrons de GeoSPARQL, SAREF, QUDT, OWL-Time et SKOS sont-ils respectés ?* | Cohérence externe ; modularité | Domaine intrinsèque | Violations des contraintes OntoClean ; accord entre annotateurs (κ) ; conformité par standard ; ratio termes réutilisés / introduits | OntoClean (`ontoclean/`, trois annotateurs) ; tableau de conformité (T13) ; tableau de réutilisation (T14) |
| **QR8** D'autres équipes la comprennent, sans redondance. *R-D ; Q : chaque terme a-t-il un libellé et une définition FR et EN, sans doublon ni conflit ?* | Compréhensibilité ; concision ; intelligibilité | Domaine intrinsèque ; domaine extrinsèque | Termes avec libellé et définition FR/EN ; conflits de libellés ; pièges P08, P20, P22, P32 ; problèmes qSKOS ; désaccords de la revue | Script d'annotations ; OOPS! ; qSKOS (GoT, `values.ttl`) ; revue protocolisée des directions de thèse |
| **QR9** Les requêtes du routage tiennent dans un temps compatible avec un calcul d'itinéraire interactif. *R-C ; Q : combien de temps prennent les CQ et le raisonnement, et comment cela évolue-t-il avec la taille ?* | Efficacité | Application extrinsèque | Temps médian par CQ (à froid, à chaud ; spatiales / non spatiales) ; temps de classification par raisonneur ; courbe à 1, 10 et 100 % du dump | Fuseki 5.6.0 et pyoxigraph ; ROBOT ; protocole micro/macro de Geographica |
| **QR10** Une donnée dégradée est signalée, jamais utilisée en silence. *R-A, R-C ; Q : une géométrie absente, une unité manquante, une valeur hors vocabulaire, une Requirement ou une Condition mal formée sont-elles attrapées, et une requête échoue-t-elle plutôt que de répondre faux ?* | Exactitude (résistance aux données dégradées) | Application extrinsèque | Jeux dégradés repérés / jeux dégradés (environnement, profils) ; réponses fausses silencieuses | Jeux d'essai dégradés de l'environnement et des profils (profils mal formés injectés dans un magasin local, jamais dans Fuseki) ; SHACL ; requêtes |
| **QR11** On l'étend à de nouvelles sources et de nouveaux usages sans changer le modèle. *R-D ; Q : que coûte l'ajout d'un facteur ou d'un cas d'usage, et rien ne régresse-t-il ?* | Adaptabilité | Application extrinsèque | Classes, propriétés et tests ajoutés ou modifiés ; non-régression (matrice des tests × modelets) ; cas d'usage intégrés | Exercice d'extension ; matrice BoT × modelets (SAMOD) ; autres cas d'usage (phase 7) |
| **QR12** Elle est trouvable, accessible, citable et réutilisable. *R-D ; Q : l'IRI se résout-elle, la licence et les métadonnées sont-elles déclarées, la version est-elle archivée ?* | Disponibilité ; accessibilité ; crédibilité | ISO/IEC 25012 | Résultats FOOPS! par catégorie F, A, I, R ; négociation de contenu (Turtle, HTML, IRI de classe) ; licence ; DOI | FOOPS! ; `curl` sur w3id ; WIDOCO ; Zenodo |
| **QR13** Les CQ sont pertinentes et traçables. *R-A, R-B ; Q : chaque CQ remonte-t-elle à un besoin et descend-elle jusqu'à un axiome et un test ?* | Pertinence | Domaine extrinsèque | CQ tracées (besoin → CQ → axiome → test) ; archétypes couverts ; accord juge LLM / tests / humain (κ) | Matrice de traçabilité ; archétypes de Ren et al. et de Keet ; juge LLM (`llm-judge/`) |

Caractéristiques de Wilson et al. sans exigence propre : la **complexité** est relevée en QR5 pour décrire
l'ontologie, pas pour la juger ; la **possibilité de restauration** et la **volatilité** relèvent de la maintenance
(versions Git et Zenodo), décrite en QR12.

## 3. Plan par phases

Chaque étape dit l'exigence qu'elle sert. Les mesures portent sur une version candidate taguée (`v1.1.0-rc.N`), on
corrige, on remesure, puis `run_all.py` rejoue tout sur le tag final.

| Phase | Étapes | Exigences |
|---|---|---|
| **0 Exigences de qualité pour Opaline** | rôles, exigences, questions, seuils d'acceptation (ce fichier) | toutes |
| **1 Geler et rendre reproductible** | tag `v1.1.0-rc.N` ; `eval/` avec un script par étape, un rapport JSON par étape lié au commit, `run_all.py` ; relevé de l'environnement | toutes (répétabilité) |
| **2 Vérification formelle** | conformité au langage (`riot`, `qparse`, profil OWL 2 DL) ; consistance et cohérence (2 configurations, les autres pour le diagnostic) ; non-interférence avec les imports ; expressivité ; OOPS! ; OntoClean | QR3, QR4, QR5, QR7 |
| **3 Validation par les CQ** | classement EKAW ; vérification d'inférence ; couverture CQ → SPARQL et régime d'inférence ; matrice BoT × modelets ; archétypes et traçabilité ; juge LLM supplémentaire ; mutation testing | QR1, QR2, QR3, QR11, QR13 |
| **4 Qualité de l'instanciation** | SHACL avec régime explicite, sur l'ABox et sur `graph/rules` et `graph/profiles` ; tests des formes (ni faux positif ni faux négatif) ; couverture des formes ; qSKOS ; provenance | QR6, QR8 |
| **5 Interopérabilité et FAIR** | conformité aux standards ; réutilisation et ratio ; FOOPS!, négociation de contenu, WIDOCO, WebVOWL, plan de maintenance | QR7, QR12 |
| **6 Performance et robustesse** | coût du raisonnement ; temps des CQ ; montée en charge ; données dégradées (environnement et profils) ; puis requêtes du routeur | QR9, QR10 |
| **7 Réutilisabilité** | autres cas d'usage ; intégrabilité ; gains mesurés | QR11 |
| **Revue humaine** (en parallèle, dès la fin de la phase 2) | revue protocolisée des directions de thèse ; questionnaire à des praticiens (à décider) | QR7, QR8 |

La couverture par rapport aux étiquettes OSM (T10) est reportée tant que le graphe ne contient presque qu'OSM ; son
absence figure dans les limites.
