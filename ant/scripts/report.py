"""Generate reports in ../out from bounce.cba (read-only)."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from antfile import *
from collections import Counter

import sys as _sys, os as _os  # noqa: E402
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..', '..'))
import paths  # noqa: E402
OUT = paths.ANT_OUT
A = AntFile(); d = A.d; T = A.T
cnt = Counter(a.tname for a in A.assets)

# 1. schema
with open(os.path.join(OUT, 'types.txt'), 'w', encoding='utf-8') as f:
    for t in T:
        f.write('[%d] %s  hash=0x%08x size=0x%x align=%d instances=%d @0x%x\n' % (
            t['idx'], t['name'], t['hash'], t['size'], t['align'], cnt[t['name']], t['pos']))
        if t['base']['kind']:
            f.write('    +0x%03x <BaseClass> %s (polymorphic embedded object)\n' % (t['base']['off'], kname(t['base']['kind'])))
        for x in sorted(t['fields'], key=lambda x: x['off']):
            f.write('    +0x%03x %-28s %s%s\n' % (x['off'], kname(x['kind'], T, x['reftype']), x['name'],
                                               ' [%d]' % x['b'] if x['b'] > 1 else ''))

# 2. assets
with open(os.path.join(OUT, 'assets.tsv'), 'w', encoding='utf-8') as f:
    f.write('index\toffset\tsize\ttype\tname\tguid\n')
    for a in A.assets:
        f.write('%d\t0x%08x\t%d\t%s\t%s\t%s\n' % (a.idx, a.off, a.size, a.tname, a.name, a.guid.hex()))
with open(os.path.join(OUT, 'asset_type_counts.txt'), 'w') as f:
    for n, c in cnt.most_common():
        f.write('%6d  %s\n' % (c, n))


def ref_asset(g):
    return A.byguid.get(g) if g != b'\0' * 16 else None
def field_off(a, name):
    for x in a.type['fields']:
        if x['name'] == name:
            return a.payload + x['off']
def guid_list(a, name):
    o = field_off(a, name); n = u32(d, o); p = struct.unpack_from('>Q', d, o + 8)[0]
    return [d[a.base + p + 16 * i:a.base + p + 16 * i + 16] for i in range(n)]
def guid_at(o):
    return d[o:o + 16]
def label(a):
    return '%s "%s" @0x%x' % (a.tname, a.name, a.off) if a else '(null)'


# 3. dunk packages
def expand(a, ind, f, seen, leaves):
    if a is None:
        f.write(ind + '(null)\n'); return
    if a.tname == 'ChooserControllerAsset':
        pol = ref_asset(guid_at(field_off(a, 'PolicyAsset')))
        f.write('%s%s  policy=%s\n' % (ind, label(a), pol.tname if pol else None))
        if a.off in seen:
            f.write(ind + '  (already expanded above)\n'); return
        seen.add(a.off)
        for g in guid_list(a, 'EntryAssetList'):
            e = ref_asset(g); fl = A.flatten(e)
            extras = ['%s=%s(@0x%x)' % (p, round(v, 4) if isinstance(v, float) else v, o)
                      for p, k, o, v in fl if k in ('f32', 's32', 'u32')]
            ctl = [(p, o) for p, k, o, v in fl if p.endswith('ControllerAsset') and k == 'assetref']
            f.write('%s  - entry %s %s\n' % (ind, e.tname, ' '.join(extras)))
            for p, o in ctl:
                expand(ref_asset(guid_at(o)), ind + '      ', f, seen, leaves)
    elif a.tname == 'ProxyControllerAsset':
        f.write('%s%s -> default=%s\n' % (ind, label(a), label(ref_asset(guid_at(field_off(a, 'DefaultControllerAsset'))))))
    else:
        leaves.append(a); f.write(ind + label(a) + '\n')

pk = {}
with open(os.path.join(OUT, 'dunk_packages.txt'), 'w', encoding='utf-8') as f:
    f.write('ProxyBankAsset = package. Each AssetListItems entry is an AssetRefPairAsset mapping a proxy slot\n'
            '(UserController = ProxyControllerAsset "proxy_*") to the controller used for that slot in this package\n'
            '(DefaultController = usually a ChooserControllerAsset "DunkPackage*"/"AlleyoopPackage*").\n'
            'Choosers expand to entries (weights/thresholds with file offsets) -> clip controllers.\n\n')
    for a in A.assets:
        if a.tname == 'PlayerLogicAsset':
            f.write('== %s: ProxyBankMapping (bounce.db column -> bank pointer)\n' % label(a))
            for p, k, o, v in A.flatten(a, None):
                if 'ProxyBankMapping' in p:
                    f.write('   %s = %s\n' % (p, v))
    f.write('\n')
    for a in A.assets:
        if a.tname != 'ProxyBankAsset':
            continue
        par = ref_asset(guid_at(field_off(a, 'ParentProxyBankAsset')))
        f.write('=' * 100 + '\nPACKAGE %s  parent=%s\n' % (label(a), label(par)))
        seen = set(); leaves = []
        for g in guid_list(a, 'AssetListItems'):
            pr = ref_asset(g)
            u = ref_asset(guid_at(field_off(pr, 'UserController')))
            dc = ref_asset(guid_at(field_off(pr, 'DefaultController')))
            f.write('  SLOT %s   (pair @0x%x, DefaultController ref @0x%x)\n' % (
                u.name if u else None, pr.off, field_off(pr, 'DefaultController')))
            expand(dc, '    ', f, seen, leaves)
        pk[a.name] = {'parent': par.name if par else None, 'leaves': sorted(set(l.name for l in leaves))}
        f.write('  -> %d distinct leaf controllers\n\n' % len(pk[a.name]['leaves']))
with open(os.path.join(OUT, 'dunk_packages_summary.json'), 'w') as f:
    json.dump(pk, f, indent=1)

# 4. tuning
TUNE_TYPES = ['LocoTuner', 'PlayerModuleData', 'DunkTuner', 'ShotTuner', 'AttributeModifierEffectAsset',
              'EffectCollectionAsset', 'GameStateModifierEffectAsset', 'PlayerLogicAsset', 'BallLogicAsset',
              'TurboRuleAsset', 'OnFireRuleAsset']
extra = [t['name'] for t in T if cnt[t['name']] and t['name'] not in TUNE_TYPES and
         any(s in t['name'] for s in ('Tuner', 'Rule', 'Mechanic', 'Logic', 'Bonus', 'Config'))]
TUNE_TYPES += sorted(extra) + ['FloatAsset', 'IntegerAsset', 'BoolAsset']
bez = set()
def fmt(v):
    if isinstance(v, float): return '%.6g' % v
    if isinstance(v, tuple): return str(tuple(round(x, 4) if isinstance(x, float) else x for x in v))
    return str(v)
with open(os.path.join(OUT, 'tuning.txt'), 'w', encoding='utf-8') as f, \
        open(os.path.join(OUT, 'tuning.tsv'), 'w', encoding='utf-8') as g:
    f.write('Editable values: file offset is absolute in bounce.cba; f32/s32 are big-endian.\n'
            'Same-size in-place edits only. assetref = 16-byte GUID of the referenced asset.\n\n')
    g.write('type\tasset\tasset_offset\tfield\tkind\tfile_offset\tvalue\n')
    for tn in TUNE_TYPES:
        L = [a for a in A.assets if a.tname == tn]
        if not L:
            continue
        f.write('#' * 100 + '\n# %s (%d)\n' % (tn, len(L)))
        for a in L:
            f.write('-- %s\n' % label(a))
            for p, k, o, v in A.flatten(a, None):
                f.write('   %-45s %-8s @0x%08x  %s\n' % (p, k, o, fmt(v)))
                g.write('%s\t%s\t0x%x\t%s\t%s\t0x%x\t%s\n' % (tn, a.name, a.off, p, k, o, fmt(v)))
                if k == 'assetref' and isinstance(v, str) and v.startswith('BezierFunction') and tn in ('DunkTuner', 'ShotTuner'):
                    bez.add(v)
    f.write('#' * 100 + '\n# BezierFunction curves referenced by DunkTuner/ShotTuner\n')
    for a in A.assets:
        if a.tname == 'BezierFunction' and ('BezierFunction "%s"' % a.name) in bez:
            f.write('-- %s\n' % label(a))
            for p, k, o, v in A.flatten(a, None):
                f.write('   %-45s %-8s @0x%08x  %s\n' % (p, k, o, fmt(v)))
                g.write('BezierFunction\t%s\t0x%x\t%s\t%s\t0x%x\t%s\n' % (a.name, a.off, p, k, o, fmt(v)))

# 5. everything (search aid), excluding raw animation data
SKIP = {'Vbr2AnimationAsset'}
with open(os.path.join(OUT, 'all_values.tsv'), 'w', encoding='utf-8') as g:
    g.write('type\tasset\tasset_offset\tfield\tkind\tfile_offset\tvalue\n')
    for a in A.assets:
        if a.tname in SKIP:
            continue
        for p, k, o, v in A.flatten(a, 64):
            g.write('%s\t%s\t0x%x\t%s\t%s\t0x%x\t%s\n' % (a.tname, a.name, a.off, p, k, o, fmt(v)))
print('done')
