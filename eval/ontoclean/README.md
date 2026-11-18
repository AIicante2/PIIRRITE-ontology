# OntoClean

Étape 9 du protocole (phase 2, exigence QR7) : vérifier que la taxonomie de PIIRRITE ne confond pas types et rôles,
entités et valeurs.

## Méta-propriétés (Guarino & Welty)

| Méta-propriété | Valeurs | Question à se poser pour une classe φ |
|---|---|---|
| Rigidité R | +R rigide, -R semi-rigide, ~R anti-rigide | Une instance de φ peut-elle cesser de l'être sans cesser d'exister ? Jamais : +R. Toujours possible : ~R. Pour certaines instances seulement : -R |
| Identité I | +I, -I | φ fournit-elle (ou hérite-t-elle) un critère pour dire si deux instances sont la même ? |
| Unité U | +U, -U, ~U | Chaque instance est-elle un tout, unifié par une même relation (+U) ? aucune ne l'est (~U) ? ni l'un ni l'autre (-U) ? |
| Dépendance D | +D, -D | Une instance de φ ne peut-elle exister sans une instance d'une autre classe, qui n'en est ni une partie ni un constituant ? |

## Protocole (décidé le 2026-11-18)

1. **A1** (l'assistant de la session d'évaluation) tague toutes les classes, avec une confiance et une justification
   par classe : `tags-A1.csv`.
2. **A2** (l'auteur de l'ontologie) vérifie et corrige à la main : `tags-A2.csv`.
3. **A3**, une session indépendante qui n'a vu ni `tags-A1.csv` ni `tags-A2.csv`, tague à l'aveugle avec les seules
   consignes ci-dessous : `tags-A3.csv`.
4. Le script contrôle chaque fichier et mesure l'accord (κ de Cohen par méta-propriété) :

   ```
   python eval/ontoclean/check_ontoclean.py eval/ontoclean/tags-A1.csv eval/ontoclean/tags-A2.csv eval/ontoclean/tags-A3.csv --json eval/ontoclean/rapport.json
   ```

5. Les désaccords sont journalisés puis résolus ; le taux de désaccord initial est rapporté, et les tags finaux sont
   ceux de l'auteur de l'ontologie.

On rapporte toujours l'accord brut à côté du κ : quand une valeur domine (presque toutes les classes sont +R), un
seul désaccord fait tomber κ à 0 alors que 16 tags sur 17 coïncident (paradoxe du κ, Feinstein & Cicchetti, 1990).

Ce que le script vérifie : la complétude et la forme des tags ; les contraintes de subsomption C1 à C5 (anti-rigidité,
identité, unité, anti-unité, dépendance portées vers le bas) ; l'individuation sortale (avertissement) ; l'accord entre
annotateurs. Ce qu'il ne vérifie pas : que deux critères d'identité ou d'unité sont *les mêmes*, l'expansibilité
sortale (elle demande l'histoire des instances), et la justesse des tags eux-mêmes, qui reste un jugement.

## Consignes pour l'annotateur A3 (à transmettre telles quelles)

> Tu tagues les classes de l'ontologie PIIRRITE selon OntoClean (Guarino & Welty), sans consulter d'autre fichier de
> tags du dépôt (`eval/ontoclean/tags-*.csv`). Lis `modelet_5/TBox.ttl` (définitions, commentaires, axiomes) et, pour
> les deux classes importées, la définition de GeoSPARQL (`geo:Feature`) et de SAREF 4 (`saref:FeatureOfInterest`).
> Pour chacune des 17 classes suivantes : `geo:Feature`, `saref:FeatureOfInterest`, `piirrite:PointOfInterest`,
> `piirrite:PolylineOfInterest`, `piirrite:AreaOfInterest`, `piirrite:NavigablePath`, `piirrite:UserProfile`,
> `piirrite:Requirement`, `piirrite:Condition`, `piirrite:AtomicCondition`, `piirrite:ComposedCondition`,
> `piirrite:DistanceFactor`, `piirrite:RequiredValue`, `piirrite:Operator`, `piirrite:ComparisonOperator`,
> `piirrite:LogicalOperator`, `piirrite:DistanceType`, attribue R (+R, -R, ~R), I (+I, -I), U (+U, -U, ~U) et D (+D, -D), une confiance
> (haute, moyenne, faible) et une justification d'une ou deux phrases, en t'appuyant sur le sens voulu par la TBox, pas
> sur les noms seuls. Écris le résultat dans `eval/ontoclean/tags-A3.csv`, avec l'en-tête
> `classe,R,I,U,D,confiance,justification` et les classes en CURIE (`piirrite:Requirement`, `geo:Feature`…). Ne corrige
> rien dans l'ontologie.
