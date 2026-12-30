import random

from cls_narrative.stage3 import Doc, append_ledger, attribution, run

TEXT = ("The county plan to consolidate water districts would raise household rates sharply while "
        "moving control away from elected local boards, a change critics describe as a quiet transfer "
        "of public assets that residents never voted on and that auditors have not reviewed in any "
        "public session this year, leaving ratepayers with little recourse once it takes effect.")


def doc(i, outlet, body=TEXT, hour=1, day=1):
    return Doc.from_dict({"doc_id": i, "outlet": outlet, "url": f"https://{outlet}/{i}",
                          "published_at": f"2026-12-{day:02d}T{hour:02d}:00:00Z", "title": i, "body": body})


def three():
    return [doc("a", "one.example"), doc("b", "two.example", hour=5), doc("c", "three.example", hour=9)]


def clusters(records):
    return records[1:]


def reasons(records):
    return {e["doc_id"]: e["reason"] for e in records[0]["excluded"]}


def test_unattributed_convergence_fires():
    assert len(clusters(run(three()))) == 1


def test_wire_and_unlabelled_copies_excluded():
    records = run([doc("w", "wire.example", "SALEM, Ore. (AP) — " + TEXT, hour=0)] + three())
    assert reasons(records) == {"w": "wire", "a": "copy_of_attributed",
                                "b": "copy_of_attributed", "c": "copy_of_attributed"}
    assert not clusters(records)


def test_later_wire_story_does_not_erase_earlier_cluster():
    records = run(three() + [doc("w", "wire.example", "(Reuters) - " + TEXT, day=2)])
    assert len(clusters(records)) == 1


def test_attribution_markers():
    assert attribution(doc("x", "o.example", "PORTLAND /PRNewswire/ -- " + TEXT)) == "press_release"
    assert attribution(doc("x", "o.example", TEXT + " according to Reuters.")) == "cites_wire"
    assert attribution(doc("x", "o.example", "SALEM (UPI) -- " + TEXT)) == "wire"
    assert attribution(doc("x", "o.example", TEXT + " Syndicated from a partner.")) == "syndicated"
    assert attribution(doc("x", "o.example", "The AP exam results reported by schools. " + TEXT)) is None


def test_window_and_outlet_minimum():
    late = three()[:2] + [doc("c", "three.example", day=9)]
    assert not clusters(run(late))
    same = three()[:2] + [doc("c", "two.example", hour=9)]
    assert not clusters(run(same))


def test_cross_citation_is_not_independent():
    cited = three()[:2] + [doc("c", "three.example", TEXT + " First seen at one.example.", hour=9)]
    assert not clusters(run(cited))


def test_order_independent_no_floats_idempotent(tmp_path):
    docs = three()
    first = run(docs)
    random.Random(7).shuffle(docs)
    assert run(docs) == first

    def walk(v):
        assert not isinstance(v, float)
        for x in (v.values() if isinstance(v, dict) else v if isinstance(v, list) else []):
            walk(x)

    walk(first)
    ledger = tmp_path / "l.jsonl"
    assert append_ledger(ledger, first) == 2
    assert append_ledger(ledger, first) == 0
