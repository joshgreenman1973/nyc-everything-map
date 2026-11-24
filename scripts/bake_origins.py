"""Bake country of birth for the foreign-born population, by census tract and
neighborhood, from ACS 2020-2024 table B05006 (Place of Birth for the
Foreign-Born Population in the United States).

Countries are the table's country lines. The United Kingdom and China are kept
whole (their sub-lines are dropped), the Azores line is left inside Portugal,
and the "Other ..." and "n.e.c." residual lines are dropped because they name
no country. People born in Puerto Rico or abroad to American parents are
counted as native born by the Census Bureau, so they are not in this table.

Neighborhood (NTA) figures sum the tracts with City Planning's tract-to-NTA
equivalency (hm78-6dwm); their margins of error are the root sum of squares
of the tract margins, the bureau's standard approximation for a sum.

Run:  CENSUS_API_KEY=... python3 scripts/bake_origins.py
Writes: docs/data/origins.json
"""
import json, math, os, sys, urllib.request
from collections import defaultdict

KEY = os.environ.get('CENSUS_API_KEY') or sys.exit('CENSUS_API_KEY not set')
COUNTIES = ['005', '047', '061', '081', '085']
TOP = 6
RENAME = {
    'United Kingdom (inc. Crown Dependencies)': 'United Kingdom',
    'Czechoslovakia (includes Czech Republic and Slovakia)': 'Czech Republic or Slovakia',
    'North Macedonia (Macedonia)': 'North Macedonia',
    'Democratic Republic of Congo (Zaire)': 'Democratic Republic of the Congo',
    'Congo': 'Republic of the Congo',
    'Burma (Myanmar)': 'Myanmar',
    'Korea': 'Korea',
}

def countries():
    g = json.load(urllib.request.urlopen('https://api.census.gov/data/2024/acs/acs5/groups/B05006.json'))['variables']
    labels = {k[:-1]: v['label'] for k, v in g.items() if k.startswith('B05006_') and k.endswith('E')}
    keep = {}
    for var, lab in labels.items():
        parts = [p.rstrip(':') for p in lab.split('!!')[2:]]   # drop "Estimate", "Total:"
        if not parts:
            continue
        leaf = parts[-1]
        parent = parts[-2] if len(parts) > 1 else ''
        if parent in ('United Kingdom (inc. Crown Dependencies)', 'China', 'Portugal'):
            continue                       # sub-lines of a country kept whole
        if leaf in ('United Kingdom (inc. Crown Dependencies)', 'China'):
            keep[var] = RENAME.get(leaf, leaf); continue
        if lab.endswith(':'):
            continue                       # continent or region subtotal
        if leaf.startswith('Other ') or 'n.e.c.' in leaf:
            continue
        keep[var] = RENAME.get(leaf, leaf)
    return keep

def fetch(vars_, geo):
    out = defaultdict(dict)
    for i in range(0, len(vars_), 45):
        chunk = vars_[i:i + 45]
        u = f'https://api.census.gov/data/2024/acs/acs5?get={",".join(chunk)}&{geo}&key={KEY}'
        data = json.load(urllib.request.urlopen(u))
        hdr = data[0]
        for row in data[1:]:
            rec = dict(zip(hdr, row))
            gid = rec['state'] + rec['county'] + rec['tract']
            for v in chunk:
                x = rec.get(v)
                out[gid][v] = max(0, int(float(x))) if x not in (None, '') else 0
    return out

def main():
    C = countries()
    names = sorted(set(C.values()))
    idx = {n: i for i, n in enumerate(names)}
    print(len(C), 'country lines')
    vars_ = ['B05006_001E', 'B05006_001M'] + [v + s for v in C for s in ('E', 'M')]
    eq = {r['geoid']: r['ntacode'] for r in json.load(urllib.request.urlopen(
        'https://data.cityofnewyork.us/resource/hm78-6dwm.json?$limit=3000'))}
    tracts = {}
    for c in COUNTIES:
        tracts.update(fetch(vars_, f'for=tract:*&in=state:36%20county:{c}'))
        print(c, len(tracts))

    def pack(fbE, fbM, est, moe):
        top = sorted(((e, n) for n, e in est.items() if e > 0), reverse=True)[:TOP]
        return [fbE, fbM, [[idx[n], e, moe[n]] for e, n in top]]

    t_out, nta_est, nta_moe2, nta_fb, nta_fbm2 = {}, defaultdict(lambda: defaultdict(int)), defaultdict(lambda: defaultdict(float)), defaultdict(int), defaultdict(float)
    for gid, d in tracts.items():
        est, moe = defaultdict(int), defaultdict(int)
        for v, n in C.items():
            est[n] += d[v + 'E']; moe[n] = max(moe[n], d[v + 'M'])   # one line per country here, so max() is the line's own margin
        fbE, fbM = d['B05006_001E'], d['B05006_001M']
        if fbE:
            t_out[gid] = pack(fbE, fbM, est, moe)
        nta = eq.get(gid)
        if nta:
            nta_fb[nta] += fbE; nta_fbm2[nta] += fbM ** 2
            for n in est:
                nta_est[nta][n] += est[n]; nta_moe2[nta][n] += moe[n] ** 2
    n_out = {}
    for nta, est in nta_est.items():
        moe = {n: round(math.sqrt(v)) for n, v in nta_moe2[nta].items()}
        n_out[nta] = pack(nta_fb[nta], round(math.sqrt(nta_fbm2[nta])), est, moe)
    out = {'vintage': 'ACS 2020-2024 5-year, table B05006', 'names': names, 't': t_out, 'n': n_out}
    json.dump(out, open('docs/data/origins.json', 'w'), separators=(',', ':'))
    print(len(t_out), 'tracts,', len(n_out), 'neighborhoods')

if __name__ == '__main__':
    main()
