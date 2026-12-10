"""Dividing the hunt: planning, tiers, order, fallbacks, privacy and the assembled answer."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from maria.agent import divide
from maria.agent.divide import (PlanError, Subtask, assign_tiers, batches, estimate_complexity, parse_plan, schedule,
                                subtask_messages, suggest_tiers, switches_vessels, synthesis_block, tier_chains,
                                worth_dividing)
from maria.config import DivideSettings
from maria.llm.client import ModelError

from test_agent import Scripted, text, turn

REQUEST = ("I'm launching a small bakery. 1. Prove that my pricing formula p = c * 1.6 + 0.4 keeps a margin above "
           "35% for every cost c over 2. 2. List five names for the shop. 3. Write a short welcome sign using the "
           "best name. 4. Draft a weekly baking schedule for two people.")


def plan(*tasks, divide_flag=True):
    return json.dumps({"divide": divide_flag, "subtasks": list(tasks)})


def task(ident, title, complexity, importance=3, deps=(), instructions=None):
    return {"id": ident, "title": title, "instructions": instructions or f"Do this: {title}.",
            "complexity": complexity, "importance": importance, "depends_on": list(deps)}


# -- the plan ---------------------------------------------------------------------------------------------------------
def test_plans_are_validated_renumbered_and_capped():
    content = "```json\n" + plan(task("proof", "Prove the margin", 5, 5), task("names", "Five names", 1, 2),
                                 task("sign", "Welcome sign", 2, 3, deps=["names", "ghost", "sign"]),) + "\n```"
    tasks = parse_plan(content, max_subtasks=6)
    assert [t.id for t in tasks] == ["t1", "t2", "t3"]
    assert tasks[2].depends_on == ["t2"]                 # unknown and self dependencies dropped
    assert parse_plan(plan(divide_flag=False)) is None
    assert parse_plan(plan(task("a", "Only one", 3))) is None
    many = parse_plan(plan(*[task(f"x{i}", f"Part {i}", 2) for i in range(10)]), max_subtasks=4)
    assert len(many) == 4
    trailing = '{"divide": true, "subtasks": [{"title": "A", "instructions": "a"}, {"title": "B", "instructions": "b"},],}'
    assert len(parse_plan(trailing)) == 2
    with pytest.raises(PlanError):
        parse_plan("I would rather not.")


def test_dependencies_by_position_and_cycles_are_handled():
    tasks = parse_plan(plan(task("a", "A", 2, deps=["b"]), task("b", "B", 2, deps=["a"]), task("c", "C", 2, deps=[1])))
    assert tasks[2].depends_on == ["t1"]
    assert tasks[1].depends_on == ["t1"] and tasks[0].depends_on == []      # the cycle loses its forward edge
    assert sorted(schedule(tasks)) == ["t1", "t2", "t3"]


def test_complexity_is_checked_against_the_words():
    assert estimate_complexity("Prove the theorem rigorously and analyse the edge cases of the algorithm.") >= 4
    assert estimate_complexity("List three colours.") == 1
    hard = "Prove rigorously that the algorithm's complexity is optimal, analyse every edge case and derive the bound."
    tasks = parse_plan(plan(task("a", "Proof", 1, instructions=hard), task("b", "Names", 1)))
    assert tasks[0].complexity == 2                        # a planner's implausible '1' moves a step toward the words
    tasks = parse_plan(plan({"title": "Proof", "instructions": hard}, {"title": "Names", "instructions": "List names."}))
    assert tasks[0].complexity >= 4 and tasks[1].complexity <= 2      # no rating: the words decide


def test_order_puts_the_hardest_first_and_keeps_the_strong_vessel_in_one_stretch():
    tasks = [Subtask("t1", "names", "", 1, 2), Subtask("t2", "pricing proof", "", 5, 5),
             Subtask("t3", "sign", "", 2, 3, ["t1"]), Subtask("t4", "schedule", "", 3, 4),
             Subtask("t5", "check", "", 4, 4, ["t1"])]
    assign_tiers(tasks)
    assert [t.tier for t in tasks] == ["light", "strong", "light", "standard", "strong"]
    order = schedule(tasks)
    # t1 unlocks the strong t5, so it runs first; then both strong ones back to back; then standard; then light.
    assert order == ["t1", "t2", "t5", "t4", "t3"]
    by_id = {t.id: t for t in tasks}
    assert batches(order, by_id, parallel=2) == [["t1"], ["t2"], ["t5"], ["t4"], ["t3"]]
    light = [Subtask(f"l{i}", "x", "", 1, 3) for i in range(3)]
    assign_tiers(light)
    assert batches(schedule(light), {t.id: t for t in light}, parallel=2) == [["l0", "l1"], ["l2"]]


def test_tier_chains_fall_back_downwards_and_to_the_conversation():
    settings = DivideSettings(strong=["cloudy/big"])
    routes = {"general": ["local/mid"], "fast": [], "reasoning": ["ignored/model"]}
    chains = tier_chains(settings, routes, ["local/m"])
    assert chains == {"strong": ["cloudy/big", "local/mid", "local/m"], "standard": ["local/mid", "local/m"],
                      "light": ["local/mid", "local/m"]}
    assert switches_vessels(chains)
    plain = tier_chains(DivideSettings(), {}, ["local/m"])
    assert not switches_vessels(plain)
    assert tier_chains(DivideSettings(), {"reasoning": ["r/x"]}, ["local/m"])["strong"][0] == "r/x"


def test_only_large_multi_part_requests_are_divided_automatically():
    assert worth_dividing(REQUEST)
    assert not worth_dividing("hello there")
    assert not worth_dividing("Explain how a clock escapement works, please.")
    short = "Please write a poem about the moon. Then explain the meter. Also translate it into French."
    assert not worth_dividing(short)                      # three parts, but too small to be worth extra calls
    assert worth_dividing("Please write a sonnet about the moon over an old cathedral town. Then explain the meter "
                          "you used, line by line. Also translate it into French, keeping the rhyme where you can.")


def test_subtasks_see_only_their_own_work_and_dependencies():
    done = Subtask("t1", "Five names", "List names", 1, 2, status="done", output="1. Ember & Oat")
    failed = Subtask("t2", "Proof", "Prove it", 5, 5, status="failed", error="no vessel")
    sign = Subtask("t3", "Welcome sign", "Write the sign with the best name", 2, 3, ["t1", "t2"])
    content = subtask_messages(REQUEST, sign, [done, failed])[1]["content"]
    assert "Ember & Oat" in content and "Write the sign" in content and "could not be completed" in content
    block = synthesis_block([done, failed, sign], ["t2", "t1", "t3"])
    assert "Ember & Oat" in block and "not completed" in block and "data from other models" in block


def test_tier_suggestions_use_big_free_cloud_models_and_a_small_local_one():
    def provider(ident, locality, models, kind="openai", enabled=True, discovered_at=1.0):
        return SimpleNamespace(id=ident, kind=kind, enabled=enabled, models=models, custom=False,
                               discovered_at=discovered_at, effective_locality=lambda: locality)
    providers = [provider("demo", "local", ["maria-echo"], kind="demo"),
                 provider("ollama", "local", ["qwen3:8b", "llama3.2:3b", "gemma3:27b"]),
                 provider("openrouter", "cloud", ["nvidia/nemotron-3-ultra-550b-a55b:free", "nvidia/lite-9b:free"]),
                 provider("gemini", "cloud", []), provider("groq", "cloud", ["llama-3.3-70b-versatile"])]
    keys = {"openrouter", "gemini", "ollama"}
    tiers = suggest_tiers(providers, available=lambda ref: ref.split("/")[0] in keys, active="ollama/qwen3:8b",
                          suggested=lambda pid: ("gemini-3.5-flash",) if pid == "gemini" else ())
    assert tiers["strong"][0] == "openrouter/nvidia/nemotron-3-ultra-550b-a55b:free"
    assert all(not ref.startswith("groq/") for ref in tiers["strong"])       # no key: not suggested
    assert tiers["light"] == ["ollama/llama3.2:3b"] and tiers["standard"] == ["ollama/qwen3:8b"]
    assert divide.parameter_size("nemotron-3-ultra-550b-a55b") == 550
    # a hearth never seen running: its preset names are only examples, so nothing local is offered from it
    unseen = [provider("ollama", "local", ["llama3.2", "qwen3"], discovered_at=0.0), providers[2]]
    tiers = suggest_tiers(unseen, available=lambda ref: True, active="")
    assert all(not ref.startswith("ollama/") for refs in tiers.values() for ref in refs)
    assert suggest_tiers(unseen, available=lambda ref: True, active="ollama/qwen3")["standard"] == ["ollama/qwen3"]


# -- in a real turn ---------------------------------------------------------------------------------------------------
PLAN = plan(task("proof", "Prove the pricing margin", 5, 5),
            task("names", "Five shop names", 1, 2),
            task("schedule", "Weekly baking schedule", 3, 4, deps=["proof"]))


def test_a_divided_turn_sends_only_the_hard_part_to_the_strong_vessel(make_app):
    local = Scripted([text(PLAN)], [text("Mon-Sat: bake at 5am.")], [text("1. Ember & Oat")],
                     [text("Here is your plan, all of it.")])
    cloud = Scripted([text("Proof: for c > 2, margin = (0.6c+0.4)/(1.6c+0.4) > 35%.")])
    app = make_app({"local": local, "cloudy": cloud}, divide={"strong": ["cloudy/big"]})

    async def scenario():
        conversation = app.new_conversation(veil="ask")
        run = await turn(app, conversation["id"], "/divide " + REQUEST, approve="allow")
        # Only the strong subtask went to the cloud, and it saw neither the conversation nor the other parts' prompts.
        assert len(cloud.calls) == 1
        sent = cloud.calls[0]["messages"][1]["content"]
        assert "Prove the pricing margin" in sent and "Five shop names" not in sent
        plan_event = next(e for e in run.events if e["type"] == "division" and e["stage"] == "plan")
        assert plan_event["order"] == ["t1", "t3", "t2"]          # hardest first, light last
        models = {t["id"]: t["model"] for t in plan_event["subtasks"]}
        assert models == {"t1": "cloudy/big", "t2": "local/m", "t3": "local/m"}
        # The schedule subtask depended on the proof and received its result.
        schedule_prompt = local.calls[1]["messages"][1]["content"]
        assert "margin = (0.6c+0.4)" in schedule_prompt
        # The final answer was written by the conversation's vessel, with every result in its system prompt.
        final_system = local.calls[-1]["messages"][0]["content"]
        assert "Your helpers' work" in final_system and "Ember & Oat" in final_system
        answer = app.store.active_path(conversation["id"])[-1]
        assert answer["content"] == "Here is your plan, all of it."
        division = answer["meta"]["division"]
        assert [t["status"] for t in division["subtasks"]] == ["done", "done", "done"]
        assert division["planner"] == "local/m"
    asyncio.run(scenario())


def test_a_failing_strong_vessel_hands_its_subtask_down_and_a_veil_keeps_it_home(make_app):
    local = Scripted([text(PLAN)], [text("proof done locally")], [text("schedule")], [text("names")], [text("Final.")])
    cloud = Scripted(ModelError("rate limited", kind="rate_limit", status=429, retryable=True))
    app = make_app({"local": local, "cloudy": cloud}, divide={"strong": ["cloudy/big"]})

    async def scenario():
        open_conversation = app.new_conversation(veil="open")
        run = await turn(app, open_conversation["id"], "/divide " + REQUEST)
        retry = next(e for e in run.events if e["type"] == "subtask" and e["status"] == "retry")
        assert retry["model"] == "cloudy/big"
        division = app.store.active_path(open_conversation["id"])[-1]["meta"]["division"]
        proof = division["subtasks"][0]
        assert proof["status"] == "done" and proof["model"] == "local/m" and proof["tried"] == ["cloudy/big"]

        local.scripts = [[text(PLAN)], [text("a")], [text("b")], [text("c")], [text("Veiled final.")]]
        cloud.calls.clear()
        veiled = app.new_conversation(veil="veiled")
        await turn(app, veiled["id"], "/divide " + REQUEST)
        assert not cloud.calls                                    # the veil: no cloud vessel, even for one part
        assert app.store.active_path(veiled["id"])[-1]["content"] == "Veiled final."
    asyncio.run(scenario())


def test_automatic_division_only_when_it_switches_vessels(make_app):
    local = Scripted([text("Answered in one go.")])
    app = make_app({"local": local})

    async def scenario():
        conversation = app.new_conversation(veil="open")
        await turn(app, conversation["id"], REQUEST)              # every tier is the same vessel: no division
        assert len(local.calls) == 1 and "division" not in app.store.active_path(conversation["id"])[-1]["meta"]

        app.update_settings({"divide": {"strong": ["cloudy/big"]}})
        local.scripts = [[text(plan(divide_flag=False))], [text("Small after all.")]]
        local.calls.clear()
        run = await turn(app, conversation["id"], REQUEST)       # large and multi-part: she plans first
        assert any(e["type"] == "division" and e["stage"] == "planning" for e in run.events)
        assert app.store.active_path(conversation["id"])[-1]["content"] == "Small after all."

        app.update_settings({"divide": {"auto": False}})
        local.scripts = [[text("No planning.")]]
        local.calls.clear()
        await turn(app, conversation["id"], REQUEST)
        assert len(local.calls) == 1
    asyncio.run(scenario())
