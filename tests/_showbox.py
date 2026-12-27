"""_showbox.py -- TeX's \\showbox printout read back into a node tree, every dimension in sp.

print_scaled prints a dimension so that TeX's own scan of it gives the same sp back; sp() is that scan. The tree is
[(kind, data, children)]: ('box', (h|v, height, depth, width, shift)), ('char', (font tag, code)), ('kern', w),
('glue', (w, stretch text, fil)), ('rule', (h, d, w or None)); anything else ('?', line).
"""
import re
FONT = {'OML/cmm/m/it': 'cmmi', 'OT1/cmr/m/n': 'cmr', 'OMS/cmsy/m/n': 'cmsy', 'OMX/cmex/m/n': 'cmex', 'T1/cmr/m/n': 'ecrm', 'T1/ptm/m/n': 'ptmr8t',
        'T1/cmr/bx/n': 'ecbx', 'T1/cmr/m/it': 'ecti', 'T1/cmr/bx/it': 'ecbi', 'T1/ptm/b/n': 'ptmb8t',
        'T1/ptm/m/it': 'ptmri8t', 'T1/ptm/b/it': 'ptmbi8t', 'OT1/cmr/bx/n': 'cmbx', 'OT1/cmr/m/it': 'cmti',
        'OT1/ptm/b/n': 'ptmb7t', 'OT1/ptm/m/it': 'ptmri7t',
        'OT1/ztmcm/m/n': 'zptmcm7t', 'OML/ztmcm/m/it': 'zptmcm7m', 'OMS/ztmcm/m/n': 'zptmcm7y', 'OMX/ztmcm/m/n': 'zptmcm7v'}
def sp(t):
    """TeX's scan of a decimal pt value (round_decimals then * 2^16), as print_scaled's output reads back"""
    neg = t.startswith('-'); t = t.lstrip('-')
    a, _, b = t.partition('.')
    digits = [int(c) for c in b[:17]]
    f = 0
    for d in reversed(digits): f = (f + d * 131072) // 10
    v = int(a) * 65536 + (f + 1) // 2
    return -v if neg else v
def parse(lines, i, depth):
    """nodes at this depth: [(kind, data, children)]"""
    out = []
    pre = '.' * depth
    while i < len(lines) and lines[i].startswith(pre) and not lines[i].startswith(pre + '.'):
        l = lines[i][depth:]; i += 1
        m = re.match(r'\\([hv])box\(([-\d.]+)\+([-\d.]+)\)x([-\d.]+)(.*)$', l)
        if m:
            kids, i = parse(lines, i, depth + 1)
            sh = re.search(r'shifted ([-\d.]+)', m.group(5))
            out.append(('box', (m.group(1), sp(m.group(2)), sp(m.group(3)), sp(m.group(4)), sp(sh.group(1)) if sh else 0), kids)); continue
        m = re.match(r'\\rule\(([-\d.]+)\+([-\d.]+)\)x([-\d.]+|\*)', l)
        if m: out.append(('rule', (sp(m.group(1)), sp(m.group(2)), None if m.group(3) == '*' else sp(m.group(3))), [])); continue
        m = re.match(r'\\kern ?([-\d.]+)', l)
        if m: out.append(('kern', sp(m.group(1)), [])); continue
        m = re.match(r'\\glue(?:\([^)]*\))? ([-\d.]+)(?: plus ([-\d.]+)(fil+)?)?(?: minus ([-\d.]+)(fil+)?)?', l)
        if m: out.append(('glue', (sp(m.group(1)), m.group(2), m.group(3)), [])); continue
        m = re.match(r'\\(\S+)/(\d+(?:\.\d+)?) (.+)$', l)
        if m:
            fam = FONT.get(m.group(1), m.group(1))
            ch = re.sub(r' \(ligature .*\)$', '', m.group(3))         # a ligature prints its parts after it
            if ch.startswith('^^') and len(ch) == 4: code = int(ch[2:], 16)
            elif ch.startswith('^^'): code = ord(ch[2]) + (64 if ord(ch[2]) < 64 else -64)
            else: code = ord(ch)
            out.append(('char', (fam + str(int(float(m.group(2)))), code), [])); continue
        if l.startswith('\\mathon') or l.startswith('\\mathoff') or l.startswith('\\penalty'): continue
        out.append(('?', l, []))
    return out, i
def boxes(log):
    """[(w, h, d, [absolute items])] for every \\showbox in a log; items ('c', font, code, x, y) with y down from the
    baseline, ('r', x, top y, w, h, d)"""
    res = []
    for blk in log.split('> \\box0=')[1:]:
        blk = re.sub(r'(\\[A-Z0-9]+/[^ \n]+/[\d.]+ )\n', r'\1^^J', blk)        # char 10 is printed raw
        lines = blk.strip('\n').split('\n')
        m = re.match(r'\\hbox\(([-\d.]+)\+([-\d.]+)\)x([-\d.]+)', lines[0])
        nodes, _ = parse(lines, 1, 1)
        res.append((sp(m.group(3)), sp(m.group(1)), sp(m.group(2)), nodes))
    return res
