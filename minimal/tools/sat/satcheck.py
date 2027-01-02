"""Shared input step of the routed-DDR checkers (check.py, check5.py, check7.py, check8.py): the board's DDR tracks and
vias, per net, in mm. usage in a checker: b, NETS, tr, vi = satcheck.load_routes(sys.argv)"""
import collections

import pcbnew
import satio as pg

LAYER_NAMES = {pcbnew.F_Cu: 'F', pcbnew.In1_Cu: 'I1', pcbnew.In4_Cu: 'I4', pcbnew.B_Cu: 'B'}


def _key(t):
    return (t.GetNetname(), t.GetClass(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y)


def load_routes(argv, nets_path='nets.json'):
    """argv = [script, board, (baseline board)] -> (board, nets, tracks, vias).
    nets: nets.json (short net name -> U1/U2 balls). tracks[net]: (layer F|I1|I4|B|?, x1, y1, x2, y2) per track,
    vias[net]: (x, y) rounded to 1 um, for the DDR nets of nets.json only. Copper that the baseline board already
    has (same net, kind and end points) is left out, so only what the router added is checked."""
    mm = pcbnew.ToMM
    board = pcbnew.LoadBoard(argv[1])
    nets = pg.read_json(nets_path)
    base = pcbnew.LoadBoard(argv[2]) if len(argv) > 2 else None
    known = {_key(t) for t in base.GetTracks()} if base else set()
    tracks = collections.defaultdict(list); vias = collections.defaultdict(list)
    for t in board.GetTracks():
        if _key(t) in known: continue
        n = t.GetNetname().split('/')[-1]
        if n not in nets: continue
        if t.GetClass() == 'PCB_VIA':
            vias[n].append((round(mm(t.GetPosition().x), 3), round(mm(t.GetPosition().y), 3)))
        else:
            tracks[n].append((LAYER_NAMES.get(t.GetLayer(), '?'), mm(t.GetStart().x), mm(t.GetStart().y),
                              mm(t.GetEnd().x), mm(t.GetEnd().y)))
    return board, nets, tracks, vias
