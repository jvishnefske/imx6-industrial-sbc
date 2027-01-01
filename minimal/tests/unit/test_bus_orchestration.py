"""The tools/bus/ drivers that run the CP-SAT lattice router (solve_lat.py) as a child process and combine its
answers: incremental.py, polish.py, addnets.py, seedcheck.py and blockset.py. The child process is the
FakeSolver from toolharness.py, whose answers the tests choose, so the drivers' accept / block / improve logic is
checked exactly."""
import json
import os

import pytest

from toolharness import MINIMAL, read_json, write_json

TERM = {'DRAM_D0': {'i1': 10, 'i2': 12}, 'DRAM_DQS0_P': {'i1': 14, 'i2': 14}, 'DRAM_DQS0_N': {'i1': 16, 'i2': 16},
        'DRAM_A1': {'i1': 60, 'i2': 62}, 'DRAM_A2': {'i1': 61, 'i2': 63}}


def solution(nets, obj=0):
    return {'nets': {n: {'x': sorted(TERM).index(n) if n in TERM else 0} for n in nets}, 'obj': obj}


def test_incremental_keeps_nets_while_feasible_and_records_blocked_ones(tmp_path, run_tool, fake_solver, capsys):
    lat = write_json(tmp_path / 'lat.json', {'term': TERM})
    order = tmp_path / 'order.txt'
    order.write_text('# DDR byte lane 0 first\nDRAM_D0\nDRAM_DQS0_P,DRAM_DQS0_N\n\nDRAM_A1\nDRAM_A2\n', encoding='utf-8')

    def decide(nets, opts):              # A1 and A2 cannot be routed together
        return None if {'DRAM_A1', 'DRAM_A2'} <= set(nets) else solution(nets)
    solver = fake_solver(decide)
    run_tool('tools/bus/incremental.py', lat, order, tmp_path / 'out')
    out = tmp_path / 'out'
    res = read_json(out / 'result.json')
    assert res == {'accepted': ['DRAM_D0', 'DRAM_DQS0_P', 'DRAM_DQS0_N', 'DRAM_A1'], 'blocked': ['DRAM_A2'],
                   'solution': str(out / 'step02.json')}
    # one solo solve per group seeds the hints, then one step solve per group (no --local: no wide retry)
    solo = [c for c in solver.calls if 'feas' not in c[2]]
    assert sorted(c[2]['nets'] for c in solo) == ['DRAM_A1', 'DRAM_A2', 'DRAM_D0', 'DRAM_DQS0_P,DRAM_DQS0_N']
    steps = [c for c in solver.calls if 'feas' in c[2]]
    assert [c[2]['nets'] for c in steps] == ['DRAM_D0', 'DRAM_D0,DRAM_DQS0_P,DRAM_DQS0_N',
                                             'DRAM_D0,DRAM_DQS0_P,DRAM_DQS0_N,DRAM_A1',
                                             'DRAM_D0,DRAM_DQS0_P,DRAM_DQS0_N,DRAM_A1,DRAM_A2']
    assert set(read_json(out / 'hint.json')['nets']) == set(TERM)
    log = (out / 'incremental.log').read_text(encoding='utf-8').splitlines()
    assert [line.split(':')[1].split()[0] for line in log] == ['OK', 'OK', 'OK', 'BLOCKED']
    assert "blocked ['DRAM_A2']" in capsys.readouterr().out


def test_incremental_from_a_seed_pins_far_nets_and_retries_wide(tmp_path, run_tool, fake_solver):
    lat = write_json(tmp_path / 'lat.json', {'term': TERM})
    seed = write_json(tmp_path / 'seed.json', solution(['DRAM_D0', 'DRAM_A1']))
    order = tmp_path / 'order.txt'
    order.write_text('DRAM_D0\nDRAM_A2\n', encoding='utf-8')
    pinned = []

    def decide(nets, opts):
        fixed = read_json(opts['fix'])['nets'] if 'fix' in opts else {}
        pinned.append(sorted(fixed))
        return None if 'DRAM_A1' in fixed else solution(nets)    # A2 needs A1 free to move
    solver = fake_solver(decide)
    run_tool('tools/bus/incremental.py', lat, order, tmp_path / 'out', '--seed', seed, '--local', '1')
    res = read_json(tmp_path / 'out' / 'result.json')
    assert res['accepted'] == ['DRAM_A1', 'DRAM_D0', 'DRAM_A2']
    assert res['blocked'] == []
    steps = [c for c in solver.calls if 'feas' in c[2]]
    assert len(steps) == 1                 # D0 was in the seed already; A2: the tight window pins D0 only
    assert pinned[-1] == ['DRAM_D0']


def test_polish_re_solves_sliding_windows_and_keeps_improvements(tmp_path, run_tool, fake_solver, capsys):
    nets = ['DRAM_D0', 'DRAM_DQS0_P', 'DRAM_DQS0_N', 'DRAM_A1', 'DRAM_A2']
    lat = write_json(tmp_path / 'lat.json', {'term': TERM})
    sol = write_json(tmp_path / 'sol.json', solution(nets, obj=100))
    free_sets = []

    def decide(all_nets, opts):
        free = sorted(set(all_nets) - set(read_json(opts['fix'])['nets']))
        free_sets.append(free)
        cur = read_json(opts['hint'])
        if free == ['DRAM_A1', 'DRAM_A2']:
            return None                                           # this window has nothing better
        return solution(all_nets, obj=cur['obj'] - 10)
    fake_solver(decide)
    run_tool('tools/bus/polish.py', lat, sol, tmp_path / 'out.json', '--passes', '1', '--width', '10')
    # window width 10, step 5 from x0 = 6: mids are 11, 14, 16, 61, 62; the DQS0 pair is always freed together
    assert free_sets == [['DRAM_D0', 'DRAM_DQS0_N', 'DRAM_DQS0_P'], ['DRAM_D0', 'DRAM_DQS0_N', 'DRAM_DQS0_P'],
                         ['DRAM_DQS0_N', 'DRAM_DQS0_P'], ['DRAM_A1', 'DRAM_A2'], ['DRAM_A1', 'DRAM_A2']]
    assert read_json(tmp_path / 'out.json')['obj'] == 70
    out = capsys.readouterr().out
    assert out.count('no improvement') == 2
    assert out.strip().endswith('final obj 70')


def test_addnets_greedy_orders_keep_the_largest_feasible_set(tmp_path, run_tool, fake_solver, capsys):
    lat = write_json(tmp_path / 'lat.json', {'term': TERM})
    hint = write_json(tmp_path / 'hint.json', solution(TERM))
    out = tmp_path / 'add.json'

    def decide(nets, opts):              # D0 and A1 conflict; the base pair is always there
        assert nets[:2] == ['DRAM_DQS0_P', 'DRAM_DQS0_N']
        for n in nets[2:]:
            assert opts['maxvia'].count(n + ':4') == 1
            assert n in opts['gapB']
            assert n in opts['relax-escape']
        return None if {'DRAM_D0', 'DRAM_A1'} <= set(nets) else solution(nets)
    fake_solver(decide)
    run_tool('tools/bus/addnets.py', lat, hint, out, 'DRAM_D0,DRAM_A1,DRAM_A2', '--orders', '3',
             '--base', 'DRAM_DQS0_P,DRAM_DQS0_N', '--time', '5')
    best = capsys.readouterr().out.strip().splitlines()[-1]
    assert best.startswith('BEST 2 ')
    kept = sorted(read_json(out)['nets'])
    assert len(kept) == 4
    assert 'DRAM_A2' in kept
    assert not {'DRAM_D0', 'DRAM_A1'} <= set(kept)
    assert not os.path.exists(str(out) + '.try')


@pytest.mark.parametrize('nets', ['DRAM_D0,$(id)', 'DRAM_D0 --fix', 'DRAM_D0;rm'])
def test_addnets_refuses_net_lists_that_are_not_plain_words(tmp_path, run_tool, fake_solver, nets):
    lat = write_json(tmp_path / 'lat.json', {'term': TERM})
    fake_solver(lambda nets, opts: pytest.fail('solver must not run'))
    with pytest.raises(SystemExit, match='refusing argument'):
        run_tool('tools/bus/addnets.py', lat, lat, tmp_path / 'o.json', nets)


def test_seedcheck_keeps_seed_nets_until_one_conflicts(tmp_path, run_tool, fake_solver, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / 'lat.json', {'term': TERM})
    write_json(tmp_path / 'sol.json', solution(TERM))
    (tmp_path / 'nets40.txt').write_text('DRAM_D0\nDRAM_A15\nDRAM_A1\nDRAM_A2\nDRAM_DQS0_P\n', encoding='utf-8')

    def decide(nets, opts):
        pinned = read_json(opts['fix'])['nets']
        assert sorted(pinned) == sorted(nets)
        return None if nets[-1] == 'DRAM_A2' else solution(nets)
    fake_solver(decide)
    run_tool('tools/bus/seedcheck.py', 'lat.json', 'sol.json', 'kept.json', MINIMAL / 'tools')
    assert sorted(read_json(tmp_path / 'kept.json')['nets']) == ['DRAM_A1', 'DRAM_D0', 'DRAM_DQS0_P']
    out = capsys.readouterr().out
    assert 'conflict: DRAM_A2 status INFEASIBLE' in out
    assert out.strip().endswith('kept 3')


@pytest.mark.parametrize('conc', [False, True])
def test_blockset_finds_the_minimal_blocking_set(tmp_path, run_tool, fake_solver, capsys, conc):
    brd = write_json(tmp_path / 'brd.json', {})
    solver = None

    def decide(nets, opts):
        assert nets == ['DRAM_D9']
        assert ('gapB' in opts) == conc
        free = solver.calls[-2][3]['FREE_NETS'].split(',')       # env of the lattice.py run just before
        fixed = {'D1', 'D3', 'D5', 'D7'} - set(free)
        return None if {'D3', 'D5'} <= fixed else solution([])
    solver = fake_solver(decide)
    run_tool('tools/bus/blockset.py', brd, 'D9', 'D1,D3,D5,D7', '--tmp', tmp_path, *(['--conc'] if conc else []))
    out = capsys.readouterr().out.splitlines()
    assert out[:2] == ['all fixed feasible? False', 'none fixed feasible? True']
    assert out[-1] == "minimal blocking set: ['D3', 'D5']"
    lattice_runs = [c for c in solver.calls if c[0] == 'lattice.py']
    assert lattice_runs[0][1] == [brd, os.path.join(MINIMAL / 'tools', 'bus', '..', 'sat', 'data', 'nets.json'),
                                  os.path.join(str(tmp_path), 'bs_lat.json')]
    assert json.loads(json.dumps(lattice_runs[0][3]['BAND_LAYERS'])) == 'B,I1,I4'
