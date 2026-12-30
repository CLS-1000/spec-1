import json
import random

from cls_narrative.comments import Comment, main, run

LETTER = ("I urge the agency to reject this rule because it would raise costs for small farms "
          "across our county and weaken the protections that families rely on for clean water.")
RU = ("Я прошу агентство отклонить это правило потому что оно повысит расходы для малых ферм "
      "нашего округа и ослабит защиту чистой воды от которой зависят наши семьи каждый день "
      "и на которую мы рассчитываем уже много лет подряд.")


def c(i, body=LETTER, docket="D1", name="", hour=1, copies=1):
    return Comment.from_dict({"doc_id": str(i), "docket_id": docket, "body": body, "filer_name": name,
                              "submitted_at": f"2026-12-01T{hour:02d}:00:00Z", "copies": copies})


def found(records):
    return [r for r in records if r["record_type"] == "comment_template_cluster"]


def test_one_comment_is_never_a_signal():
    assert not found(run([c(1)]))


def test_dockets_are_not_pooled():
    assert not found(run([c(i, docket=f"D{i}") for i in range(3)]))


def test_names_alone_do_not_fire_and_are_not_written():
    rows = [c(1, "word " * 30, name="Sierra Club"), c(2, "other " * 30, name="Sierra Club", docket="D2")]
    records = run(rows)
    assert not found(records) and "Sierra" not in json.dumps(records)


def test_copies_and_non_latin_text():
    assert found(run([c(1, copies=500)]))[0]["comments"] == 500
    assert found(run([c(i, RU) for i in range(3)]))[0]["distinct_texts"] == 1


def test_short_only_docket_does_not_crash():
    assert run([c(i, "no") for i in range(3)])[0]["too_short_to_compare"] == 3


def test_order_independent_and_cli_idempotent(tmp_path, capsys):
    rows = [c(i, LETTER + f" My farm number is {i}.", hour=i) for i in range(1, 6)]
    first = run(rows)
    random.Random(3).shuffle(rows)
    assert run(rows) == first and found(first)
    src, out = tmp_path / "in.jsonl", tmp_path / "out.jsonl"
    src.write_text("".join(json.dumps({"doc_id": str(i), "docket_id": "D1", "body": LETTER,
                                       "submitted_at": "2026-12-01T00:00:00Z"}) + "\n" for i in range(3)))
    assert main([str(src), str(out)]) == 0 and main([str(src), str(out)]) == 0
    assert "0 records written" in capsys.readouterr().out
