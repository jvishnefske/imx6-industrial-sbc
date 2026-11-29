"""Every item of checklist/imx6dq_checklist.yaml has exactly one test (function) carrying its marker, and the
test name follows test_<section>_<table-item>_<slug>."""
import collections


def test_meta_checklist_coverage(request, checklist):
    by_id = collections.defaultdict(set)
    for it in request.session.items:
        m = it.get_closest_marker('checklist')
        if m:
            by_id[m.args[0]].add(it.originalname if hasattr(it, 'originalname') else it.name)
    ids = [i['id'] for i in checklist['items']]
    missing = [i for i in ids if i not in by_id]
    extra = sorted(set(by_id) - set(ids))
    multi = {i: sorted(v) for i, v in by_id.items() if len(v) > 1}
    misnamed = []
    for i in checklist['items']:
        tbl, num = i['id'].split('-')[1].split('.')
        want_tail = f"_{tbl}_{num}_{i['slug']}"
        for fn in by_id.get(i['id'], ()):
            if not fn.endswith(want_tail):
                misnamed.append(f"{i['id']}: {fn} (want ...{want_tail})")
    assert not (missing or extra or multi or misnamed), dict(missing=missing, extra=extra, multi=multi,
                                                              misnamed=misnamed)
