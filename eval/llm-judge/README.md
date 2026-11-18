# Juge LLM supplémentaire pour les questions de compétence

Phase 3 du protocole, exigences QR2 et QR13. Décidé le 2026-11-18 : un LLM sert de **juge supplémentaire** pour la
vérification des CQ, **jamais de seul juge**, et ses caractéristiques sont figées ici avant toute exécution.

- `config.json` : le protocole figé (tâche, paramètres, nombre d'exécutions, agrégation, entrées, sortie, mesures,
  journal, données envoyées). Seul le modèle reste à choisir (`modele.a_choisir`).
- `prompt-cq-verification.md` : le gabarit du prompt, écrit pour ce protocole.

Principe :

1. le juge reçoit l'énoncé d'une CQ, la TBox et un extrait du vocabulaire, jamais notre requête ni la réponse
   attendue ;
2. il rend un verdict (oui / non) et une requête SPARQL, trois fois, et l'on garde le verdict majoritaire ;
3. **sa requête est exécutée** sur le même magasin que `validation.py`, ce que ne fait pas OE-Assist : le juge ne
   décide donc pas seul de ce qu'une requête renvoie ;
4. on mesure l'accord (brut, κ de Cohen, F1 macro) avec nos tests et, sur un échantillon, avec l'auteur ;
5. chaque désaccord est revu par un humain, et le verdict final est humain.

Pièges connus, d'après la littérature citée dans `config.json` : une suggestion fausse dégrade le jugement humain
qu'elle accompagne (Lippolis et al.) ; les sorties varient selon le modèle (Alharbi et al.) ; une CQ mal formulée fait
échouer le juge. D'où l'exécution des requêtes, le vote sur trois exécutions et la revue humaine des désaccords.

Le script d'exécution sera écrit en phase 3, une fois le modèle choisi.
