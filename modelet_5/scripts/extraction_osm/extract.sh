#!/usr/bin/env bash
# OpenStreetMap extraction of the LyonTech-la Doua campus for PIIRRITE (modelet_5/scripts/data/osm.ttl).
# Full procedure, installation included: README.md (same folder). Runs on Ubuntu, without sudo.
#
#   bash extract.sh [working directory]       (default: ~/piirrite-osm/<today's date>)
#
# Overridable variables: REGION_URL (Geofabrik extract), OUTLINE (OSM element that delimits the area),
# OSM2RDF (osm2rdf executable).
#
# Area: every OSM element that touches the outline, i.e. with at least one node inside it, kept whole (osmium,
# "smart" strategy: complete ways, complete multipolygons). No tag filter, no buffer.
set -euo pipefail

REGION_URL=${REGION_URL:-https://download.geofabrik.de/europe/france/rhone-alpes/rhone-alpes-latest.osm.pbf}
OUTLINE=${OUTLINE:-w394434727}
OSM2RDF=${OSM2RDF:-$HOME/osm2rdf/build/apps/osm2rdf}
WORKDIR=${1:-$HOME/piirrite-osm/$(date +%Y-%m-%d)}

step() { printf '\n=== %s\n' "$*"; }
fail() { printf 'FAILED: %s\n' "$*" >&2; exit 1; }

command -v osmium >/dev/null || fail "osmium not found (sudo apt install osmium-tool)"
[ -x "$OSM2RDF" ] || fail "osm2rdf not found: $OSM2RDF (see README.md, or OSM2RDF=<path> bash extract.sh)"
command -v python3 >/dev/null || fail "python3 not found"

mkdir -p "$WORKDIR"
cd "$WORKDIR"
REGION=$(basename "$REGION_URL")

step "1/5 Downloading the regional extract ($REGION)"
if [ -f "$REGION" ] && [ -f "$REGION.md5" ]; then
    echo "Already here, not downloading again."
else
    wget -nv -O "$REGION" "$REGION_URL"
    wget -nv -O "$REGION.md5" "$REGION_URL.md5"
fi
md5sum -c "$REGION.md5" || fail "wrong MD5 checksum: delete $REGION and run again"
OSM_DATE=$(osmium fileinfo -g header.option.osmosis_replication_timestamp "$REGION" || true)
echo "OSM data timestamp: ${OSM_DATE:-unknown}"

step "2/5 Area outline ($OUTLINE)"
osmium getid -r -O -o outline.osm.pbf "$REGION" "$OUTLINE"
osmium export -O -f geojson --geometry-types=polygon -o campus-outline.geojson outline.osm.pbf
python3 - <<'EOF' || fail "the outline did not yield exactly one polygon"
import json
features = json.load(open('campus-outline.geojson', encoding='utf-8'))['features']
assert len(features) == 1 and features[0]['geometry']['type'] in ('Polygon', 'MultiPolygon'), features
print('Outline:', features[0]['geometry']['type'], '-', features[0]['properties'].get('name', 'unnamed'))
EOF

step "3/5 Extracting the elements that touch the outline"
osmium extract -O -p campus-outline.geojson -s smart -o extract.osm.pbf "$REGION"
osmium fileinfo -e extract.osm.pbf > extract-info.txt
grep -E 'Number of (nodes|ways|relations)' extract-info.txt || true

step "4/5 Converting to RDF (osm2rdf)"
"$OSM2RDF" -hhh > osm2rdf-help.txt 2>&1 || true
mkdir -p osm2rdf-cache
OSM2RDF_OPTIONS=(
    --output-format ttl --output-compression none   # plain Turtle, read as is by sources/osm.py
    --simplify-wkt 0 --simplify-geometries 0         # no simplification: graph junctions are shared vertices
    --wkt-precision 7                                # 7 decimal digits
    --add-hascentroid                                # centroids
    --no-untagged-nodes                              # untagged vertices stay inside the WKT geometries
    -t osm2rdf-cache
)
"$OSM2RDF" "${OSM2RDF_OPTIONS[@]}" -o osm.ttl extract.osm.pbf
head -c 300 osm.ttl | grep -q '@prefix' || fail "osm.ttl does not look like Turtle"
rm -rf osm2rdf-cache

step "5/5 Manifest"
{
    echo "OSM extraction for PIIRRITE (modelet_5/scripts/extraction_osm/extract.sh)"
    echo "Run on             : $(date --iso-8601=seconds)"
    echo "System             : $(lsb_release -ds 2>/dev/null || uname -sr)"
    echo "Regional extract   : $REGION_URL"
    echo "Regional MD5       : $(cut -d' ' -f1 "$REGION.md5")"
    echo "OSM data timestamp : ${OSM_DATE:-unknown}"
    echo "Outline            : $OUTLINE"
    echo "osmium             : $(osmium --version | head -1)"
    echo "osm2rdf (commit)   : $(git -C "$(dirname "$OSM2RDF")/../.." rev-parse HEAD 2>/dev/null || echo unknown)"
    echo "Commands           :"
    echo "  osmium getid -r -O -o outline.osm.pbf $REGION $OUTLINE"
    echo "  osmium export -O -f geojson --geometry-types=polygon -o campus-outline.geojson outline.osm.pbf"
    echo "  osmium extract -O -p campus-outline.geojson -s smart -o extract.osm.pbf $REGION"
    echo "  osm2rdf ${OSM2RDF_OPTIONS[*]} -o osm.ttl extract.osm.pbf"
    echo "SHA-256            :"
    sha256sum campus-outline.geojson extract.osm.pbf osm.ttl | sed 's/^/  /'
} > MANIFEST.txt
cat MANIFEST.txt

mkdir -p delivery
cp osm.ttl extract.osm.pbf campus-outline.geojson MANIFEST.txt extract-info.txt osm2rdf-help.txt delivery/
step "Done. Copy this folder back to the repository (the regional extract stays here):"
echo "  $WORKDIR/delivery"
