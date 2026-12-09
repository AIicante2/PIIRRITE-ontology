#!/usr/bin/env bash
# Extraction OpenStreetMap du campus LyonTech-la Doua pour PIIRRITE (modelet_5/scripts/data/osm.ttl).
# Procédure complète, installation comprise : LISEZMOI.md (même dossier). À lancer sur une machine Ubuntu, sans sudo.
#
#   bash extraire.sh [dossier de travail]       (par défaut : ~/piirrite-osm/<date du jour>)
#
# Variables modifiables : REGION_URL (extrait Geofabrik), CONTOUR (élément OSM qui délimite la zone),
# OSM2RDF (exécutable osm2rdf).
#
# Zone (décision du 2026-12-08) : tout élément OSM qui touche le contour, c'est-à-dire dont au moins un nœud est à
# l'intérieur, gardé en entier (osmium, stratégie « smart » : chemins complets, multipolygones complets). Aucun filtre
# d'étiquettes, aucun tampon. L'ancien dump (octobre 2025) ne gardait que ce que le contour contenait entièrement :
# les rues et les chemins qui traversent la limite manquaient.
set -euo pipefail

REGION_URL=${REGION_URL:-https://download.geofabrik.de/europe/france/rhone-alpes/rhone-alpes-latest.osm.pbf}
CONTOUR=${CONTOUR:-w394434727}
OSM2RDF=${OSM2RDF:-$HOME/osm2rdf/build/apps/osm2rdf}
TRAVAIL=${1:-$HOME/piirrite-osm/$(date +%Y-%m-%d)}

etape() { printf '\n=== %s\n' "$*"; }
echec() { printf 'ÉCHEC : %s\n' "$*" >&2; exit 1; }

command -v osmium >/dev/null || echec "osmium introuvable (sudo apt install osmium-tool)"
[ -x "$OSM2RDF" ] || echec "osm2rdf introuvable : $OSM2RDF (voir LISEZMOI.md, ou OSM2RDF=<chemin> bash extraire.sh)"
command -v python3 >/dev/null || echec "python3 introuvable"

mkdir -p "$TRAVAIL"
cd "$TRAVAIL"
REGION=$(basename "$REGION_URL")

etape "1/5 Téléchargement de l'extrait régional ($REGION)"
if [ -f "$REGION" ] && [ -f "$REGION.md5" ]; then
    echo "Déjà présent, pas de nouveau téléchargement."
else
    wget -nv -O "$REGION" "$REGION_URL"
    wget -nv -O "$REGION.md5" "$REGION_URL.md5"
fi
md5sum -c "$REGION.md5" || echec "somme MD5 incorrecte : supprimer $REGION et relancer"
DATE_OSM=$(osmium fileinfo -g header.option.osmosis_replication_timestamp "$REGION" || true)
echo "Date des données OSM : ${DATE_OSM:-inconnue}"

etape "2/5 Contour de la zone ($CONTOUR)"
osmium getid -r -O -o contour.osm.pbf "$REGION" "$CONTOUR"
osmium export -O -f geojson --geometry-types=polygon -o campus-contour.geojson contour.osm.pbf
python3 - <<'EOF' || echec "le contour n'a pas donné exactement un polygone"
import json
features = json.load(open('campus-contour.geojson', encoding='utf-8'))['features']
assert len(features) == 1 and features[0]['geometry']['type'] in ('Polygon', 'MultiPolygon'), features
print('Contour :', features[0]['geometry']['type'], '-', features[0]['properties'].get('name', 'sans nom'))
EOF

etape "3/5 Extraction des éléments qui touchent le contour"
osmium extract -O -p campus-contour.geojson -s smart -o extrait.osm.pbf "$REGION"
osmium fileinfo -e extrait.osm.pbf > extrait-info.txt
grep -E 'Number of (nodes|ways|relations)' extrait-info.txt || true

etape "4/5 Conversion en RDF (osm2rdf)"
"$OSM2RDF" -hhh > osm2rdf-aide.txt 2>&1 || true
mkdir -p osm2rdf-cache
OPTIONS_OSM2RDF=(
    --output-format ttl --output-compression none   # Turtle brut, lu tel quel par sources/osm.py
    --simplify-wkt 0 --simplify-geometries 0         # aucune simplification : les jonctions sont des sommets partagés
    --wkt-precision 7                                # 7 décimales, comme le dump précédent
    --add-hascentroid                                # centroïdes, comme le dump précédent
    --no-untagged-nodes                              # les sommets non étiquetés restent dans les WKT
    -t osm2rdf-cache
)
"$OSM2RDF" "${OPTIONS_OSM2RDF[@]}" -o osm.ttl extrait.osm.pbf
head -c 300 osm.ttl | grep -q '@prefix' || echec "osm.ttl ne ressemble pas à du Turtle"
rm -rf osm2rdf-cache

etape "5/5 Manifeste"
{
    echo "Extraction OSM pour PIIRRITE (modelet_5/scripts/extraction_osm/extraire.sh)"
    echo "Lancée le        : $(date --iso-8601=seconds)"
    echo "Machine          : $(lsb_release -ds 2>/dev/null || uname -sr)"
    echo "Extrait régional : $REGION_URL"
    echo "MD5 régional     : $(cut -d' ' -f1 "$REGION.md5")"
    echo "Date des données : ${DATE_OSM:-inconnue}"
    echo "Contour          : $CONTOUR"
    echo "osmium           : $(osmium --version | head -1)"
    echo "osm2rdf (commit) : $(git -C "$(dirname "$OSM2RDF")/../.." rev-parse HEAD 2>/dev/null || echo inconnu)"
    echo "Commandes        :"
    echo "  osmium getid -r -O -o contour.osm.pbf $REGION $CONTOUR"
    echo "  osmium export -O -f geojson --geometry-types=polygon -o campus-contour.geojson contour.osm.pbf"
    echo "  osmium extract -O -p campus-contour.geojson -s smart -o extrait.osm.pbf $REGION"
    echo "  osm2rdf ${OPTIONS_OSM2RDF[*]} -o osm.ttl extrait.osm.pbf"
    echo "SHA-256          :"
    sha256sum campus-contour.geojson extrait.osm.pbf osm.ttl | sed 's/^/  /'
} > MANIFESTE.txt
cat MANIFESTE.txt

mkdir -p livraison
cp osm.ttl extrait.osm.pbf campus-contour.geojson MANIFESTE.txt extrait-info.txt osm2rdf-aide.txt livraison/
etape "Terminé. Dossier à rapatrier sur ton poste (l'extrait régional reste ici) :"
echo "  scp -r <serveur>:$TRAVAIL/livraison <dossier local>"
