"""t144 (2026-12-26): --num-predict 48000 on tasks with a 24,576 context cut 17 of 32 answers at the context's end, and the
records read as budget overruns. ctx_full tells them apart; the start-up warning names the tasks before the run."""
from types import SimpleNamespace

import bench


def test_ctx_full_when_length_stops_before_the_budget():
    assert bench._ctx_full("length", 14594, 48000)


def test_not_ctx_full_when_the_budget_ran_out():
    assert not bench._ctx_full("length", 47998, 48000)


def test_not_ctx_full_on_a_normal_stop():
    assert not bench._ctx_full("stop", 1872, 48000)


def test_warning_names_tasks_whose_context_is_too_small():
    tasks = [SimpleNamespace(id="cs_coord_convert", num_ctx=24576), SimpleNamespace(id="ctx_big", num_ctx=65536),
             SimpleNamespace(id="plain", num_ctx=None)]
    tight = bench._answer_room_warnings(tasks, 8192, 48000)
    assert tight == ["cs_coord_convert (ctx 24576)", "plain (ctx 8192)"]


def test_no_warning_when_num_ctx_gives_room():
    tasks = [SimpleNamespace(id="cs_coord_convert", num_ctx=24576)]
    assert bench._answer_room_warnings(tasks, 65536, 48000) == []
