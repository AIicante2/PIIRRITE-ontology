# OSM extraction of the campus (PIIRRITE `osm` source)

The knowledge graph never reads OSM online: it reads a frozen dump, `modelet_5/scripts/data/osm.ttl`. This folder
describes how to renew that dump. Renewal is **manual, occasional and dated**; each renewal leaves a manifest
(sources, versions, commands, checksums) in `modelet_5/scripts/data/osm/`.

## What `extract.sh` does

1. downloads the Geofabrik regional extract (Rhône-Alpes, about 510 MB, ODbL licence) and checks its MD5 sum;
2. takes the campus outline, OSM way `394434727`, from that same file and writes it as GeoJSON;
3. keeps **every element that touches the outline** (at least one node inside), whole (`osmium extract`, `smart`
   strategy: complete ways, complete multipolygons), with no tag filter and no buffer;
4. converts the extract to Turtle with osm2rdf, without simplifying geometries (the junctions of the navigation
   graph are shared vertices);
5. writes `MANIFEST.txt` and gathers the files to bring back in `delivery/`.

Known limit: a way that crosses the outline without any node inside it (a long straight segment cutting a corner)
is not kept. This is rare; the `osm-a-corriger.csv` report would show it as a gap.

The `smart` strategy also brings in a few elements that do not touch the outline (areas pulled in through
relations). `sources/osm.py` drops the ways and relations whose geometry does not intersect the outline; nodes are
kept, since they belong to ways that are kept whole.

## 1. Installation (once, on an Ubuntu machine, with sudo)

```bash
sudo apt update
sudo apt install -y osmium-tool git g++ cmake libexpat1-dev libbz2-dev libomp-dev zlib1g-dev python3 wget
git clone https://github.com/ad-freiburg/osm2rdf.git ~/osm2rdf
cd ~/osm2rdf && mkdir -p build && cd build && cmake .. && make -j
~/osm2rdf/build/apps/osm2rdf --help | head -5
```

The packages are those of osm2rdf's `Dockerfile` (Ubuntu 24.04). The osm2rdf commit used is written to the manifest.

## 2. Extraction (without sudo)

Copy this folder to the machine, then:

```bash
bash extract.sh                      # works in ~/piirrite-osm/<today's date>
bash extract.sh /some/other/dir      # or in a directory of your choice
```

It takes a few minutes, download included. Running the script again in the same directory reuses the regional
extract already downloaded.

## 3. Bringing the result back

Copy `<working directory>/delivery/` back to the repository machine (for example with `scp -r`). It contains
`osm.ttl`, `extract.osm.pbf`, `campus-outline.geojson`, `MANIFEST.txt`, `extract-info.txt` and `osm2rdf-help.txt`
(full osm2rdf help, to check the options and their defaults).

## 4. Integration (in the repository)

- `osm.ttl` replaces `modelet_5/scripts/data/osm.ttl`;
- `extract.osm.pbf`, `campus-outline.geojson`, `MANIFEST.txt`, `extract-info.txt` and `osm2rdf-help.txt` go to
  `modelet_5/scripts/data/osm/`: with the extract and the manifest, the conversion can be redone identically without
  downloading the region again (Geofabrik does not keep its old files forever). `sources/osm.py` reads the outline
  from there;
- compare with the previous dump (entities, edges, connected components, `osm-a-corriger.csv`);
- `python -m modelet_5.scripts.instanciation`, then `python -m modelet_5.scripts.validation`, from the repository
  root;
- load into Fuseki (`python -m modelet_5.scripts.load_fuseki --ca <certificate>`), then rebuild whatever is derived
  from the knowledge graph (in OPALE: `php kg/route.php --rebuild` and `php kg/resync_profiles.php --tous`).

## History

| Date of the OSM data | Notes |
|---|---|
| 2025-10-01 (approx.) | First dump, exported from GraphDB: only what the outline fully contains. Roads and paths crossing the campus boundary were missing, hence gaps in the navigation graph. |
| 2026-12-08T21:21:32Z | First run of this procedure, with its earlier French version (`extraire.sh`); files renamed on integration: `extrait.osm.pbf` → `extract.osm.pbf`, `campus-contour.geojson` → `campus-outline.geojson`, `MANIFESTE.txt` → `MANIFEST.txt`, `extrait-info.txt` → `extract-info.txt`, `osm2rdf-aide.txt` → `osm2rdf-help.txt`. |
