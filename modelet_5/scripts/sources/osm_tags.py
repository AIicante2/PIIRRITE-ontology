"""Lecture des étiquettes OSM (sous-étape 2.4).

Une étiquette OSM est un couple (clé, valeur) : osm2rdf les fournit déjà séparés (prédicat `wiki/Key:<clé>`, objet
= valeur). On ne découpe donc jamais sur « : » : les clés composées (`addr:street`, `building:levels`) et les valeurs
qui contiennent « : » (adresses web, horaires) restent entières.

Chaque étiquette est traduite d'après la fiche de sa propriété (`scripts/data/vocabulary/properties.csv`, via le
GoT) :
  - en une ou plusieurs valeurs SAREF typées (une par élément de liste) :
      boolean  yes / no                   -> xsd:boolean
      integer  « 12 »                     -> xsd:integer
      decimal  « 5.5 », « 30 km/h »       -> xsd:decimal, converti dans l'unité de la fiche (saref:isMeasuredIn)
      enum, text, date                    -> chaîne, telle quelle
    `incline` : un pourcentage devient un décimal en %, un sens (« up », « down ») reste une chaîne ;
  - en types d'entité (`saref:hasFeatureKind`) pour les étiquettes qui classent une entité (`amenity=bench`).
Les valeurs inconnues (« ? ») ne produisent pas de valeur (inconnu n'est pas « non ») ; une valeur non conforme à sa
fiche est conservée en chaîne. Rien n'est perdu en silence : tout est compté dans le rapport.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF, SKOS

from ..creation import read_csv
from .base import saref

unit = Namespace('http://qudt.org/vocab/unit/')
OSM_WIKI_KEY = 'https://wiki.openstreetmap.org/wiki/Key:'
UNKNOWN = {'?', 'unknown', ''}
BOOLEANS = {'yes': True, 'no': False}

# facteurs de conversion vers l'unité de la fiche, selon l'unité écrite après le nombre
CONVERSIONS: dict[str, dict[str, Decimal]] = {
    'M': {'': Decimal(1), 'm': Decimal(1), 'cm': Decimal('0.01'), 'mm': Decimal('0.001'), 'km': Decimal(1000),
          'ft': Decimal('0.3048')},
    'KiloM-PER-HR': {'': Decimal(1), 'km/h': Decimal(1), 'kmh': Decimal(1), 'mph': Decimal('1.609344')},
    'PERCENT': {'': Decimal(1), '%': Decimal(1)},
}
NUMBER = re.compile(r'^\s*(-?\d+(?:[.,]\d+)?)\s*([A-Za-z/%]*)\s*$')


def value_name(prop: URIRef) -> str:
    """Last segment of a property value IRI, `<entity>/value/<name>`. A raw OSM key keeps its full name
    (`roof:height` → `roof%3Aheight`): its last part alone collides with other keys (`height`).
    Decision of 2026-12-09."""
    iri = str(prop)
    if iri.startswith(OSM_WIKI_KEY):
        return quote(iri[len(OSM_WIKI_KEY):], safe='')
    return quote(re.split(r'[#/:]', iri)[-1], safe='')


@dataclass(frozen=True)
class Spec:
    key: str
    prop: URIRef
    datatype: str
    unit: str
    separator: str
    curated: bool


@dataclass(frozen=True)
class Value:
    literal: Literal
    unit: str = ''


@dataclass(frozen=True)
class Translated:
    kinds: list[URIRef]
    values: list[tuple[URIRef, Value]]


class TagTranslator:
    def __init__(self, vocabulary: Graph) -> None:
        sheet = {r['key']: r for r in read_csv('properties.csv') if r['source'] == 'osm'}
        self.specs: dict[str, Spec] = {}
        for p in vocabulary.subjects(RDF.type, saref.Property):
            if not any(str(s).startswith(OSM_WIKI_KEY) for s in vocabulary.objects(p, DCTERMS.source)):
                continue
            key = str(next(vocabulary.objects(p, SKOS.notation)))
            r = sheet.get(key)
            self.specs[key] = Spec(key, p, r['datatype'] if r else 'text', r['unit'] if r else '',
                                   r['separator'] if r else '', r is not None)
        self.kinds: dict[str, URIRef] = {}
        for k in vocabulary.subjects(RDF.type, saref.FeatureKind):
            for tag in vocabulary.objects(k, SKOS.notation):
                self.kinds[str(tag)] = k
        self.stats: dict[str, Counter] = defaultdict(Counter)
        self.examples: dict[tuple[str, str], list[str]] = defaultdict(list)
        self.counting = True

    # -- comptes rendus ------------------------------------------------------------------------------------------
    def note(self, key: str, outcome: str, raw: str = '') -> None:
        if not self.counting:
            return
        self.stats[key][outcome] += 1
        ex = self.examples[(key, outcome)]
        if raw and len(ex) < 4 and raw not in ex:
            ex.append(raw)

    def report(self) -> list[str]:
        total = Counter()
        for c in self.stats.values():
            total.update(c)
        lines = ['Bilan global : ' + ', '.join(f'{k} {n}' for k, n in total.most_common())]
        for key in sorted(self.stats):
            c = self.stats[key]
            odd = {o: n for o, n in c.items() if o not in ('typée', 'chaîne', 'type d\'entité')}
            if odd:
                parts = [f"{o} {n} (ex. {', '.join(repr(x) for x in self.examples[(key, o)])})" for o, n in odd.items()]
                lines.append(f'{key} : ' + ' ; '.join(parts))
        return lines

    # -- traduction ----------------------------------------------------------------------------------------------
    def values(self, key: str, raw: str) -> list[Value]:
        spec = self.specs.get(key)
        if spec is None:
            self.note(key, 'clé absente du vocabulaire (chaîne)', raw)
            return [Value(Literal(raw))]
        parts = [x.strip() for x in raw.split(spec.separator)] if spec.separator else [raw.strip()]
        out = []
        for part in parts:
            if part in UNKNOWN:
                self.note(key, 'inconnue, ignorée', raw)
                continue
            v = self.convert(spec, part)
            if v is None:
                self.note(key, 'non conforme, gardée en chaîne', part)
                v = Value(Literal(part))
            else:
                self.note(key, 'typée' if v.literal.datatype else 'chaîne')
            out.append(v)
        return out

    def convert(self, spec: Spec, part: str) -> Value | None:
        dt = spec.datatype
        if spec.key == 'incline':
            m = NUMBER.match(part)
            if m and m.group(2) == '%':
                return Value(Literal(Decimal(m.group(1).replace(',', '.'))), 'PERCENT')
            return Value(Literal(part))
        if dt == 'boolean':
            return Value(Literal(BOOLEANS[part])) if part in BOOLEANS else None
        if dt in ('integer', 'decimal'):
            m = NUMBER.match(part)
            if not m:
                return None
            factors = CONVERSIONS.get(spec.unit, {'': Decimal(1)})
            factor = factors.get(m.group(2).lower())
            if factor is None:
                return None
            try:
                number = Decimal(m.group(1).replace(',', '.')) * factor
            except InvalidOperation:
                return None
            if dt == 'integer':
                if number != number.to_integral_value():
                    return None
                return Value(Literal(int(number)), spec.unit)
            return Value(Literal(number.normalize() if number != 0 else Decimal(0)), spec.unit)
        return Value(Literal(part))

    def feature_kinds(self, key: str, raw: str) -> list[URIRef]:
        found = []
        for part in {raw.strip(), *(x.strip() for x in raw.split(';'))}:
            k = self.kinds.get(f'{key}={part}')
            if k is not None and k not in found:
                found.append(k)
        if found:
            self.note(key, "type d'entité")
        return found

    def prop(self, key: str) -> URIRef:
        return self.specs[key].prop if key in self.specs else URIRef(OSM_WIKI_KEY + key)

    def translate(self, tags: list[tuple[str, str]], count: bool = True) -> Translated:
        """Types d'entité et valeurs tirés des étiquettes. `count=False` : sans compter dans le rapport (copies)."""
        saved, self.counting = self.counting, count
        try:
            kinds: list[URIRef] = []
            found: list[tuple[URIRef, Value]] = []
            for key, raw in sorted(tags):
                kinds += [k for k in self.feature_kinds(key, raw) if k not in kinds]
                found += [(self.prop(key), v) for v in self.values(key, raw)]
            return Translated(kinds, found)
        finally:
            self.counting = saved

    def add(self, subject: URIRef, tags: list[tuple[str, str]], g: Graph) -> None:
        """Ajoute à `subject` les valeurs SAREF et les types d'entité tirés de ses étiquettes."""
        self.write(subject, self.translate(tags), g)

    def write(self, subject: URIRef, translated: Translated, g: Graph) -> None:
        """Écrit des étiquettes déjà traduites sur `subject` (une entité, ou chaque tronçon d'un chemin).

        Pas de nœud blanc (D4) : une valeur reçoit un IRI dérivé de celui de son entité,
        `<entité>/value/<Propriété>`, numéroté (`/1`, `/2`…) quand la propriété a plusieurs valeurs (liste).
        """
        for kind in translated.kinds:
            g.add((subject, saref.hasFeatureKind, kind))
        found = translated.values
        per_prop = Counter(p for p, _ in found)
        rank: Counter = Counter()
        for p, v in found:
            name = value_name(p)
            rank[p] += 1
            pv = URIRef(f'{subject}/value/{name}' + (f'/{rank[p]}' if per_prop[p] > 1 else ''))
            g.add((subject, saref.hasPropertyValue, pv))
            g.add((pv, RDF.type, saref.PropertyValue))
            g.add((pv, saref.isValueOfProperty, p))
            g.add((pv, saref.hasValue, v.literal))
            if v.unit:
                g.add((pv, saref.isMeasuredIn, unit[v.unit]))
