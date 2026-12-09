# Extraction OSM du campus (source `osm` de PIIRRITE)

Le KG ne lit jamais OSM en ligne : il lit un dump figé, `modelet_5/scripts/data/osm.ttl`. Ce dossier décrit comment
renouveler ce dump. Le renouvellement est **manuel, ponctuel et daté** (décision du 2026-12-08) ; chaque
renouvellement laisse un manifeste (sources, versions, commandes, empreintes) dans `scripts/data/osm/`.

## Ce que fait `extraire.sh`

1. télécharge l'extrait régional Geofabrik (Rhône-Alpes, environ 510 Mo, licence ODbL) et vérifie sa somme MD5 ;
2. tire de ce fichier le contour du campus, la way OSM `394434727`, et l'écrit en GeoJSON ;
3. garde **tout élément qui touche le contour** (au moins un nœud à l'intérieur), en entier (`osmium extract`,
   stratégie `smart` : chemins complets, multipolygones complets), sans filtre d'étiquettes ni tampon ;
4. convertit l'extrait en Turtle avec osm2rdf, sans simplification des géométries (les jonctions du graphe de
   navigation sont les sommets partagés) ;
5. écrit `MANIFESTE.txt` et rassemble les fichiers à rapatrier dans `livraison/`.

Limite connue : un chemin qui traverse le contour sans avoir aucun nœud à l'intérieur (un long segment droit qui
coupe un angle) n'est pas gardé. C'est rare ; le rapport `osm-a-corriger.csv` le ferait apparaître comme un trou.

## 1. Installation (une fois, sur le serveur Ubuntu, avec sudo)

```bash
sudo apt update
sudo apt install -y osmium-tool git g++ cmake libexpat1-dev libbz2-dev libomp-dev zlib1g-dev python3 wget
git clone https://github.com/ad-freiburg/osm2rdf.git ~/osm2rdf
cd ~/osm2rdf && mkdir -p build && cd build && cmake .. && make -j
~/osm2rdf/build/apps/osm2rdf --help | head -5
```

Les paquets sont ceux du `Dockerfile` d'osm2rdf (Ubuntu 24.04). Le commit d'osm2rdf utilisé est noté dans le
manifeste.

## 2. Extraction (sans sudo)

Copier ce dossier sur le serveur, puis :

```bash
bash extraire.sh                     # travail dans ~/piirrite-osm/<date du jour>
```

Durée : quelques minutes (téléchargement compris). Relancer le script dans le même dossier réutilise l'extrait
régional déjà téléchargé.

## 3. Rapatriement

Depuis le poste :

```bash
scp -r <serveur>:~/piirrite-osm/<date>/livraison <dossier local>
```

`livraison/` contient `osm.ttl`, `extrait.osm.pbf`, `campus-contour.geojson`, `MANIFESTE.txt`, `extrait-info.txt`
et `osm2rdf-aide.txt` (aide complète d'osm2rdf, pour vérifier les options).

## 4. Intégration (côté dépôt)

- `osm.ttl` remplace `scripts/data/osm.ttl` ; `extrait.osm.pbf`, `campus-contour.geojson` et `MANIFESTE.txt` vont
  dans `scripts/data/osm/` : avec l'extrait et le manifeste, la conversion se refait à l'identique sans retélécharger
  la région (Geofabrik ne garde pas ses anciens fichiers indéfiniment) ;
- comparaison avec le dump précédent (entités, arêtes, composantes connexes, `osm-a-corriger.csv`) ;
- `python -m modelet_5.scripts.instanciation`, puis `validation` ;
- chargement dans Fuseki par l'utilisateur (`load_fuseki --ca <certificat>`), puis, dans OPALE,
  `php kg/route.php --rebuild` et `php kg/resync_profiles.php --tous`.
