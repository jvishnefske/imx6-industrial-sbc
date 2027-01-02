"""A recording stand-in for KiCad's pcbnew module, for the unit tests of the board tools.

KiCad (and its python bindings) is not installed where the unit tests run. The tools only need a small part of
the pcbnew API to load a board, read and edit its copper and save it; this module implements that part in plain
python and records what the tool did, so a test can check what a tool changes without KiCad:

* FromMM / ToMM convert with KiCad's 1 nm internal unit.
* LoadBoard(path) returns the FakeBoard a test registered for that path with register_board(), or an empty one.
* FakeBoard.Add() keeps the added items, Remove() / Delete() drop them (kept in .removed); FakeBoard.Save() and
  SaveBoard() record the path they were given. GetTracks() lists its tracks and vias, GetFootprints() the FOOTPRINTs
  (with their PADs) it was made with, Zones() its ZONEs.
* Layer and enum constants that the tools read at import time (F_Cu, In1_Cu, VIATYPE_THROUGH, ...) are distinct
  integers.

The methods are written in snake_case and @kicad_api adds each one under KiCad's CamelCase name too (get_netname
is also GetNetname), which is the name the tools call.
"""
import itertools

_LAYERS = ('F_Cu', 'In1_Cu', 'In2_Cu', 'In3_Cu', 'In4_Cu', 'B_Cu', 'F_SilkS', 'B_SilkS', 'F_Mask', 'B_Mask',
           'F_Paste', 'B_Paste', 'F_CrtYd', 'B_CrtYd', 'F_Fab', 'B_Fab', 'User_1', 'User_2', 'User_3', 'User_4')
for _i, _name in enumerate(_LAYERS):
    globals()[_name] = _i
LAYER_NAMES = {i: n.replace('_', '.') for i, n in enumerate(_LAYERS)}

_ids = itertools.count(1000)
_boards = {}


def __getattr__(name):
    """any other upper-case pcbnew constant (PCB_VIA_T, PAD_ATTRIB_SMD, ...) is a distinct, stable integer"""
    if name[:1].isupper() and not name.startswith('__'):
        value = next(_ids)
        globals()[name] = value
        return value
    raise AttributeError(name)


def kicad_api(cls):
    """add every public method of cls under its KiCad name as well: get_drill_value -> GetDrillValue"""
    for name, member in list(vars(cls).items()):
        if callable(member) and not name.startswith('_'):
            setattr(cls, ''.join(part.capitalize() for part in name.split('_')), member)
    return cls


def from_mm(mm):
    return int(round(mm * 1e6))


def to_mm(iu):
    return iu / 1e6


class VECTOR2I:
    def __init__(self, x, y):
        self.x, self.y = x, y

    def __eq__(self, other):
        return (self.x, self.y) == (other.x, other.y)

    def __hash__(self):
        return hash((self.x, self.y))

    def __repr__(self):
        return f'VECTOR2I({self.x}, {self.y})'


@kicad_api
class NetinfoItem:
    def __init__(self, name):
        self.name = name

    def get_netname(self):
        return self.name

    def __repr__(self):
        return f'NET({self.name})'


@kicad_api
class _Item:
    kicad_class = ''

    def __init__(self, board=None):
        self.board = board
        self.layer = self.width = self.net = None

    def get_class(self):
        return self.kicad_class

    def set_layer(self, layer):
        self.layer = layer

    def get_layer(self):
        return self.layer

    def set_width(self, w):
        self.width = w

    def get_width(self, *_layer):
        """the track width; a via's diameter (KiCad takes the layer for a via)"""
        return self.width

    def set_net(self, net):
        self.net = net

    def get_net(self):
        return self.net

    def get_netname(self):
        return self.net.GetNetname() if self.net else ''


@kicad_api
class PcbTrack(_Item):
    kicad_class = 'PCB_TRACK'

    def __init__(self, board=None):
        super().__init__(board)
        self.start = self.end = None

    def set_start(self, p):
        self.start = p

    def get_start(self):
        return self.start

    def set_end(self, p):
        self.end = p

    def get_end(self):
        return self.end

    def get_length(self):
        return ((self.end.x - self.start.x) ** 2 + (self.end.y - self.start.y) ** 2) ** 0.5


@kicad_api
class PcbVia(_Item):
    kicad_class = 'PCB_VIA'

    def __init__(self, board=None):
        super().__init__(board)
        self.via_type = self.layers = self.drill = self.position = None

    def set_via_type(self, t):
        self.via_type = t

    def set_layer_pair(self, top, bottom):
        self.layers = (top, bottom)

    def set_drill(self, d):
        self.drill = d

    def get_drill(self):
        return self.drill

    def get_drill_value(self):
        return self.drill

    def set_position(self, p):
        self.position = p

    def get_position(self):
        return self.position

    def get_start(self):
        """KiCad's PCB_VIA is a PCB_TRACK whose start and end are its position"""
        return self.position

    def get_end(self):
        return self.position


@kicad_api
class BOX2I:
    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1

    def get_left(self):
        return self.x0

    def get_top(self):
        return self.y0

    def get_right(self):
        return self.x1

    def get_bottom(self):
        return self.y1

    def get_width(self):
        return self.x1 - self.x0

    def get_height(self):
        return self.y1 - self.y0


@kicad_api
class PAD:
    """A rectangular pad: centre (x, y) and size (w, h) in internal units, on the given copper layers."""
    def __init__(self, number, net, x, y, w, h, layers, drill=0, shape=1, orientation=0.0):
        self.number, self.net, self.layers, self.shape, self.orientation = number, net, tuple(layers), shape, orientation
        self.pos, self.size, self.drill = VECTOR2I(x, y), VECTOR2I(w, h), VECTOR2I(drill, drill)
        self.footprint = None

    def get_number(self):
        return self.number

    def get_netname(self):
        return self.net

    def set_net(self, net):
        self.net = net.GetNetname()

    def get_position(self):
        return self.pos

    def get_size(self, *_layer):
        """the pad size (KiCad takes the layer for a padstack)"""
        return self.size

    def get_drill_size(self):
        return self.drill

    def get_shape(self):
        return self.shape

    def get_orientation_degrees(self):
        return self.orientation

    def is_on_layer(self, layer):
        return layer in self.layers

    def get_bounding_box(self):
        x, y, w, h = self.pos.x, self.pos.y, self.size.x, self.size.y
        return BOX2I(x - w // 2, y - h // 2, x + w // 2, y + h // 2)

    def get_parent_footprint(self):
        return self.footprint


@kicad_api
class _Outline:
    def __init__(self, box):
        self.box = box

    def b_box(self):
        return self.box


@kicad_api
class FOOTPRINT:
    def __init__(self, ref, pads=(), flipped=False, courtyard=None):
        self.ref, self.pad_list, self.flipped, self.courtyard = ref, list(pads), flipped, courtyard
        for p in self.pad_list:
            p.footprint = self

    def get_reference(self):
        return self.ref

    def pads(self):
        return list(self.pad_list)

    def is_flipped(self):
        return self.flipped

    def get_bounding_box(self, *_flags):
        """the box around its pads (KiCad's flags choose whether text and invisible items count: no text here)"""
        boxes = [p.get_bounding_box() for p in self.pad_list]
        if not boxes:
            return BOX2I(0, 0, 0, 0)
        return BOX2I(min(b.x0 for b in boxes), min(b.y0 for b in boxes), max(b.x1 for b in boxes), max(b.y1 for b in boxes))

    def get_courtyard(self, layer):
        """the courtyard outline on layer (BBox() gives its box); raises like KiCad when the footprint has none"""
        if self.courtyard is None:
            raise RuntimeError(f'no courtyard on layer {layer}')
        return _Outline(self.courtyard)


@kicad_api
class ZONE:
    def __init__(self, name, rule_area=False):
        self.name, self.rule_area = name, rule_area

    def get_zone_name(self):
        return self.name

    def get_is_rule_area(self):
        return self.rule_area


@kicad_api
class FakeBoard:
    def __init__(self, path='', nets=(), footprints=()):
        self.path = path
        self.nets = {n: NetinfoItem(n) for n in nets}
        self.items = []
        self.removed = []
        self.saved = []
        self.footprints = list(footprints)

    def net(self, name):
        return self.nets[name]

    def find_net(self, name):
        return self.nets.get(name)

    def get_nets_by_name(self):
        return dict(self.nets)

    def add(self, item):
        self.items.append(item)

    def remove(self, item):
        self.items.remove(item)
        self.removed.append(item)

    def delete(self, item):
        self.remove(item)

    def get_tracks(self):
        return [i for i in self.items if isinstance(i, (PcbTrack, PcbVia))]

    def zones(self):
        return [i for i in self.items if isinstance(i, ZONE)]

    def get_footprints(self):
        return list(self.footprints)

    def find_footprint_by_reference(self, ref):
        return next((f for f in self.footprints if f.ref == ref), None)

    def get_layer_name(self, layer):
        return LAYER_NAMES[layer]

    def tracks(self):
        return [i for i in self.items if isinstance(i, PcbTrack)]

    def vias(self):
        return [i for i in self.items if isinstance(i, PcbVia)]

    def save(self, path):
        self.saved.append(path)


def register_board(path, board):
    _boards[str(path)] = board
    return board


def reset():
    _boards.clear()


def load_board(path):
    return _boards.get(str(path)) or FakeBoard(str(path))


def save_board(path, board, *_args):
    board.saved.append(path)


# KiCad's names for the classes and functions above
NETINFO_ITEM, PCB_TRACK, PCB_VIA = NetinfoItem, PcbTrack, PcbVia
FromMM, ToMM, LoadBoard, SaveBoard = from_mm, to_mm, load_board, save_board

# the module's API as the tools see it (`import pcbnew` resolves here in the unit tests)
__all__ = [
    'LAYER_NAMES',
    'kicad_api',
    'from_mm',
    'to_mm',
    'VECTOR2I',
    'NetinfoItem',
    'PcbTrack',
    'PcbVia',
    'BOX2I',
    'PAD',
    'FOOTPRINT',
    'ZONE',
    'FakeBoard',
    'register_board',
    'reset',
    'load_board',
    'save_board',
    'NETINFO_ITEM',
    'PCB_TRACK',
    'PCB_VIA',
    'FromMM',
    'ToMM',
    'LoadBoard',
    'SaveBoard',
]
