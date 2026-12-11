"""Thinking: background work never waits for a model's musings, and the user may ask for answers without them."""
import asyncio

from maria.llm.client import BaseClient
from maria.llm.think import THINKING_ROOM, quiet
from maria.memory import reflect

from test_agent import Scripted, text, turn


class Recorder(BaseClient):
    def __init__(self, reply="A Moonlit Title"):
        self.reply, self.seen = reply, []

    async def stream(self, model, messages, *, tools=None, temperature=None, max_tokens=None, num_ctx=None):
        self.seen.append({"messages": messages, "max_tokens": max_tokens})
        yield {"type": "text", "text": self.reply}
        yield {"type": "done", "finish_reason": "stop"}


def test_only_models_that_think_by_choice_are_asked_not_to():
    messages = [{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Hello"}]
    asked = quiet("qwen/qwen3-14b", messages)
    assert asked[-1]["content"] == "Hello /no_think" and asked[0]["content"] == "Be brief."
    assert messages[-1]["content"] == "Hello"                                              # a copy; nothing changes
    for model in ("qwen/qwen3-vl-4b", "qwen3-4b-instruct-2507", "qwen3-30b-a3b-thinking-2507", "llama3.2",
                  "gemma-3-12b", "qwen3-coder-30b"):
        assert quiet(model, messages) is messages, model
    parts = quiet("qwen3:14b", [{"role": "user", "content": [{"type": "text", "text": "Look"}]}])
    assert parts[0]["content"][-1] == {"type": "text", "text": "/no_think"}
    assert quiet("qwen3-8b", [{"role": "system", "content": "Title?"}])[0]["content"].endswith("\n/no_think")


def test_background_work_asks_for_no_thinking_and_leaves_room_for_models_that_always_think():
    hybrid, always = Recorder(), Recorder()
    assert asyncio.run(reflect.make_title(hybrid, "qwen/qwen3-14b", "Hi", "Good evening")) == "A Moonlit Title"
    assert hybrid.seen[0]["messages"][-1]["content"].endswith(" /no_think") and hybrid.seen[0]["max_tokens"] == 24
    asyncio.run(reflect.make_title(always, "deepseek-r1-distill-qwen-14b", "Hi", "Good evening"))
    assert always.seen[0]["max_tokens"] == 24 + THINKING_ROOM
    assert "/no_think" not in always.seen[0]["messages"][-1]["content"]
    plain = Recorder()
    asyncio.run(plain.complete("qwen3-14b", [{"role": "user", "content": "Hi"}], max_tokens=24))
    assert plain.seen[0]["messages"][-1]["content"] == "Hi" and plain.seen[0]["max_tokens"] == 24


def test_with_thinking_off_her_answers_ask_the_model_to_answer_at_once(make_app):
    for think_first, expected in ((True, "Hello"), (False, "Hello /no_think")):
        client = Scripted([text("Good evening.")])
        app = make_app({"local": client}, active_model="local/qwen3-14b", think_first=think_first)
        app.settings.providers[-2].models = ["qwen3-14b"]

        async def scenario():
            conversation = app.new_conversation(veil="ask")
            return await turn(app, conversation["id"], "Hello")
        asyncio.run(scenario())
        assert client.calls[0]["messages"][-1]["content"] == expected
