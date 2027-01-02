"""Fixtures for the NXP i.MX 6Dual/6Quad design-checklist tests (IMX6DQ6SDLHDG Rev. 3, chapter 2).

Once per session:
  * `kicad-cli sch export netlist --format kicadxml` of minimal/rex.kicad_sch -> `board` (netlist model)
  * tools/pcb_dump.py run with KiCad's own python + pcbnew on minimal/rex.kicad_pcb -> `pcb` (layout JSON)
Outputs go to a pytest session tmp dir; the KiCad sources are only read.

KiCad comes from nix (no system KiCad). Resolution order:
  kicad-cli : $KICAD_CLI, then a kicad-small/kicad 10.x wrapper already in /nix/store,
              then `nix build nixpkgs#kicad-small --no-link --print-out-paths`
  pcbnew py : $KICAD_PYTHON + $KICAD_PYTHONPATH, else derived from the kicad-cli wrapper: its PYTHONPATH and
              the python whose libpython _pcbnew.so links to (ldd).
"""
import glob
import json
import math
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parent
BOARD_DIR = HERE.parent
SCH = BOARD_DIR / 'rex.kicad_sch'
PCB = BOARD_DIR / 'rex.kicad_pcb'
CHECKLIST = HERE / 'checklist' / 'imx6dq_checklist.yaml'
NICE = ['nice', '-n', '19']


# ----------------------------------------------------------------------------------------------- tool lookup
def _kicad_cli():
    if os.environ.get('KICAD_CLI'):
        return os.environ['KICAD_CLI']
    for pat in ('/nix/store/*-kicad-small-10.*/bin/kicad-cli', '/nix/store/*-kicad-10.*/bin/kicad-cli'):
        hits = sorted(p for p in glob.glob(pat) if os.access(p, os.X_OK))
        if hits:
            return hits[-1]
    try:
        out = subprocess.run(['nix', 'build', 'nixpkgs#kicad-small', '--no-link', '--print-out-paths'],
                             capture_output=True, text=True, timeout=1800).stdout.split()
    except (OSError, subprocess.TimeoutExpired):
        out = []
    for p in out:
        if os.path.exists(p + '/bin/kicad-cli'):
            return p + '/bin/kicad-cli'
    pytest.exit('kicad-cli not found: set KICAD_CLI or make nixpkgs#kicad-small buildable', returncode=3)
    return None  # not reached: pytest.exit() raises


def _pcbnew_python(cli):
    if os.environ.get('KICAD_PYTHON'):
        return os.environ['KICAD_PYTHON'], os.environ.get('KICAD_PYTHONPATH', '')
    try:
        text = Path(cli).read_text(errors='replace')
    except OSError:
        return None, None
    m = re.search(r"PYTHONPATH='([^']*)'", text)
    pypath = m.group(1) if m else ''
    sos = []
    for d in pypath.split(':') + re.findall(r'/nix/store/[^/\s\'"]*kicad-base[^/\s\'"]*', text):
        sos += glob.glob(d + '/_pcbnew.so') + glob.glob(d + '/lib/python3*/site-packages/_pcbnew.so')
    if not sos:
        return None, None
    so = sos[0]
    if os.path.dirname(so) not in pypath.split(':'):
        pypath = os.path.dirname(so) + (':' + pypath if pypath else '')
    ldd = subprocess.run(['ldd', so], capture_output=True, text=True).stdout
    m = re.search(r'libpython(3\.\d+)\.so[^ ]* => (\S+)', ldd)
    if not m:
        return None, None
    py = os.path.join(os.path.dirname(os.path.dirname(m.group(2))), 'bin', 'python' + m.group(1))
    return (py, pypath) if os.path.exists(py) else (None, None)


# ----------------------------------------------------------------------------------------------- values
_MULT = {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'µ': 1e-6, 'm': 1e-3, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9,
         'R': 1.0, 'r': 1.0, '': 1.0}


def parse_value(s):
    """'22u/25V' -> 2.2e-05, '4k7' -> 4700, '2R2' -> 2.2, '1k6' -> 1600, '768R' -> 768, '100pF' -> 1e-10.
    None when no leading number."""
    if s is None:
        return None
    s = s.strip().split('/')[0].split(',')[0].split()[0] if s.strip() else ''
    m = re.match(r'^(\d+(?:\.\d+)?)\s*([pnuµmkKMGRr]?)(\d*)', s)
    if not m:
        return None
    num = m.group(1) + ('.' + m.group(3) if m.group(3) and '.' not in m.group(1) else '')
    return float(num) * _MULT[m.group(2)]


def fmt(v, unit):
    if v is None:
        return '?'
    for e, p in ((1e6, 'M'), (1e3, 'k'), (1, ''), (1e-3, 'm'), (1e-6, 'u'), (1e-9, 'n'), (1e-12, 'p')):
        if abs(v) >= e * 0.9999:
            return f'{v / e:g}{p}{unit}'
    return f'{v:g}{unit}'


# ----------------------------------------------------------------------------------------------- netlist model
@dataclass
class Comp:
    ref: str
    value: str
    footprint: str
    lib: str
    fields: dict
    dnp: bool
    sheet: str
    pins: dict = field(default_factory=dict)   # pin number -> net name
    pinfunc: dict = field(default_factory=dict)  # pin number -> pin function (symbol pin name)

    @property
    def kind(self):
        return re.match(r'[A-Z]+', self.ref).group(0)

    @property
    def val(self):
        return parse_value(self.value)

    def __repr__(self):
        return f'{self.ref}({self.value}{", DNP" if self.dnp else ""})'


@dataclass
class U1Pin:
    ball: str
    func: str          # symbol pin name without the _<ball> suffix
    net: str


GND_NETS = {'GND', 'GNDA', 'GNDD', 'VSS'}


class Board:
    def __init__(self, xml_path):
        root = ET.parse(xml_path).getroot()
        self.comps = {}
        for c in root.find('components'):
            ref = c.get('ref')
            props = {p.get('name'): p.get('value') for p in c.findall('property')}
            ls = c.find('libsource')
            self.comps[ref] = Comp(
                ref=ref, value=c.findtext('value') or '', footprint=c.findtext('footprint') or '',
                lib=f"{ls.get('lib')}:{ls.get('part')}" if ls is not None else '',
                fields={f.get('name'): f.text for f in c.iter('field')}, dnp='dnp' in props,
                sheet=props.get('Sheetname', ''))
        self.nets = {}
        self.netclass = {}
        for n in root.find('nets'):
            name = n.get('name')
            self.netclass[name] = n.get('class')
            nodes = []
            for p in n.findall('node'):
                ref, pin = p.get('ref'), p.get('pin')
                nodes.append((ref, pin, p.get('pinfunction') or '', p.get('pintype') or ''))
                if ref in self.comps:
                    self.comps[ref].pins[pin] = name
                    self.comps[ref].pinfunc[pin] = p.get('pinfunction') or ''
            self.nets[name] = nodes
        self.u1 = []
        for pin, net in self.comps['U1'].pins.items():
            f = self.comps['U1'].pinfunc[pin]
            f = re.sub(r'_' + re.escape(pin) + r'$', '', f)
            self.u1.append(U1Pin(pin, f, net))

    # ---- naming
    def net(self, name):
        """full net name from an exact name or a hierarchical suffix ('/sheet/NAME' -> 'NAME')"""
        if name in self.nets:
            return name
        hits = [n for n in self.nets if n.endswith('/' + name)]
        if len(hits) != 1:
            raise KeyError(f'net {name!r}: {len(hits)} matches')
        return hits[0]

    @staticmethod
    def short(net):
        if net and net.startswith('unconnected-'):
            return 'NC'
        return net.rsplit('/', 1)[-1] if net else net

    def is_nc(self, net, populated=False):
        """no connection: no net, a KiCad unconnected-* net, or a net with <= 1 node; populated=True counts only fitted
        parts (DNP nodes dropped: a ball wired only to DNP footprints is electrically open)"""
        if net is None or net.startswith('unconnected-'):
            return True
        if populated:
            return len(self.nodes(net)) <= 1
        return len(self.nets.get(net, [])) <= 1

    def is_gnd(self, net):
        return self.short(net) in GND_NETS

    def is_power(self, net):
        s = self.short(net)
        return s.startswith('+') or self.is_gnd(net) or bool(re.match(r'(VCC|VDD|VBUS|VIN)', s))

    # ---- U1 ball <-> function <-> net
    @staticmethod
    def _alts(func):
        # '<X>' marks the selected mux function; '~{X}' (overbar) becomes 'X_B' (NXP naming: SRC_POR_B)
        return [re.sub(r'~\{([^}]*)\}', r'\1_B', a).replace('<', '').replace('>', '') for a in func.split('/')]

    def u1_pins(self, regex):
        """U1 pins whose function (any '/'-separated alternative, see _alts) fully matches regex"""
        r = re.compile(regex)
        return [p for p in self.u1 if any(r.fullmatch(a) for a in self._alts(p.func))]

    def u1_pin(self, regex):
        ps = self.u1_pins(regex)
        assert len(ps) == 1, f'U1 pin {regex!r}: {len(ps)} matches {[p.ball for p in ps]}'
        return ps[0]

    # ---- connectivity helpers
    def nodes(self, net, populated=True):
        """(Comp, pin) on a net, U1 excluded unless asked; DNP parts dropped when populated=True"""
        out = []
        for ref, pin, _, _ in self.nets.get(net, []):
            c = self.comps[ref]
            if populated and c.dnp:
                continue
            out.append((c, pin))
        return out

    def two_pin(self, net, kinds, populated=True):
        """two-terminal parts of the given kinds (R, C, FB, L, D) on a net -> [(Comp, other_net)]"""
        out = []
        for c, pin in self.nodes(net, populated):
            if c.kind in kinds and len(c.pins) == 2:
                other = [n for p, n in c.pins.items() if p != pin][0]
                out.append((c, other))
        return out

    def pulls(self, net, max_series=100.0, populated=True):
        """resistors from `net` (or its series-extended neighbours) to a power rail or GND:
        [(Comp, rail, 'up'|'down')]"""
        out = []
        for n in self.series_group(net, max_series):
            for c, other in self.two_pin(n, ('R',), populated):
                if c.val is not None and c.val <= max_series and not self.is_power(other):
                    continue
                if self.is_gnd(other):
                    out.append((c, other, 'down'))
                elif self.is_power(other):
                    out.append((c, other, 'up'))
        return out

    def series_group(self, net, max_series=100.0):
        """net plus signal nets reachable through populated series resistors <= max_series ohm (22R, 0R ...)"""
        seen, todo = {net}, [net]
        while todo:
            n = todo.pop()
            for c, other in self.two_pin(n, ('R',)):
                if c.val is not None and c.val <= max_series and not self.is_power(other) and other not in seen:
                    seen.add(other)
                    todo.append(other)
        return seen

    def caps(self, net, populated=True):
        """capacitors from net to GND: [(Comp, farad)]"""
        return [(c, c.val) for c, other in self.two_pin(net, ('C',), populated) if self.is_gnd(other)]

    def non_cap_loads(self, net, exclude=('U1',)):
        """everything on a net that is not U1 nor a cap to GND"""
        out = []
        for c, pin in self.nodes(net):
            if c.ref in exclude:
                continue
            if c.kind == 'C' and len(c.pins) == 2 and any(self.is_gnd(n) for n in c.pins.values()):
                continue
            out.append((c, pin))
        return out

    def describe(self, net):
        return f"{self.short(net)}: " + ', '.join(
            f'{c.ref}.{p}({c.value}{",DNP" if c.dnp else ""})' for c, p in self.nodes(net, populated=False))


# ----------------------------------------------------------------------------------------------- layout model
class Pcb:
    def __init__(self, d):
        self.fp = d['footprints']
        self.nets = d['nets']
        self.layers = d['layers']

    def pads(self, ref, net=None):
        return [p for p in self.fp[ref]['pads'] if net is None or p['net'] == net]

    def min_dist(self, ref_a, ref_b, net):
        """smallest XY distance (mm) between a pad of ref_a and a pad of ref_b, both on `net`"""
        best = math.inf
        for a in self.pads(ref_a, net):
            for b in self.pads(ref_b, net):
                best = min(best, math.hypot(a['x'] - b['x'], a['y'] - b['y']))
        return best

    def pad_dist(self, ref_a, ref_b, pad_b):
        b = [p for p in self.fp[ref_b]['pads'] if p['num'] == pad_b][0]
        return min(math.hypot(a['x'] - b['x'], a['y'] - b['y']) for a in self.fp[ref_a]['pads'])

    def track_len(self, net):
        return self.nets.get(net, {}).get('track_len', 0.0)


# ----------------------------------------------------------------------------------------------- fixtures
@pytest.fixture(scope='session')
def kicad_cli():
    return _kicad_cli()


@pytest.fixture(scope='session')
def kicad_out(tmp_path_factory):
    return tmp_path_factory.mktemp('kicad')


@pytest.fixture(scope='session')
def board(kicad_cli, kicad_out):
    out = kicad_out / 'rex.xml'
    r = subprocess.run(NICE + [kicad_cli, 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', str(out),
                               str(SCH)], capture_output=True, text=True, timeout=600)
    if r.returncode != 0 or not out.exists():
        pytest.exit(f'netlist export failed: {r.stderr[-1000:]}', returncode=3)
    return Board(out)


@pytest.fixture(scope='session')
def pcb(kicad_cli, kicad_out):
    py, pypath = _pcbnew_python(kicad_cli)
    if not py:
        pytest.skip('pcbnew python not found (set KICAD_PYTHON / KICAD_PYTHONPATH)')
    out = kicad_out / 'pcb.json'
    env = dict(os.environ, PYTHONPATH=pypath)
    r = subprocess.run(NICE + [py, str(HERE / 'tools' / 'pcb_dump.py'), str(PCB), str(out)], capture_output=True,
                       text=True, env=env, timeout=900)
    if r.returncode != 0 or not out.exists():
        pytest.fail(f'pcb dump failed: {r.stderr[-1500:]}')
    return Pcb(json.loads(out.read_text()))


@pytest.fixture(scope='session')
def checklist():
    return yaml.safe_load(CHECKLIST.read_text())


def pytest_configure(config):
    config.addinivalue_line('markers', 'checklist(item_id): IMX6DQ6SDLHDG Rev.3 chapter 2 checklist item id')
