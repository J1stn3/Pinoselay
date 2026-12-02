"""Small behavior tree used by attack execution."""

from __future__ import annotations

from collections.abc import Callable

SUCCESS = "success"
FAILURE = "failure"


class Node:
    def tick(self, context: dict) -> str:
        raise NotImplementedError


class Sequence(Node):
    def __init__(self, children: list[Node]) -> None:
        self.children = children

    def tick(self, context: dict) -> str:
        for child in self.children:
            result = child.tick(context)
            if result != SUCCESS:
                return result
        return SUCCESS


class Selector(Node):
    def __init__(self, children: list[Node]) -> None:
        self.children = children

    def tick(self, context: dict) -> str:
        for child in self.children:
            result = child.tick(context)
            if result != FAILURE:
                return result
        return FAILURE


class Condition(Node):
    def __init__(self, test: Callable[[dict], bool]) -> None:
        self.test = test

    def tick(self, context: dict) -> str:
        return SUCCESS if self.test(context) else FAILURE


class Action(Node):
    def __init__(self, func: Callable[[dict], None]) -> None:
        self.func = func

    def tick(self, context: dict) -> str:
        self.func(context)
        return SUCCESS


def attack_tree() -> Selector:
    def fire(context: dict) -> None:
        context["fire"] = True

    def close(context: dict) -> None:
        context["goal"] = "close"

    def strafe(context: dict) -> None:
        context["goal"] = "strafe"

    return Selector(
        [
            Sequence(
                [
                    Condition(lambda context: context["los"] and context["in_range"] and context["reaction_ready"]),
                    Action(fire),
                ]
            ),
            Sequence([Condition(lambda context: not context["in_range"]), Action(close)]),
            Action(strafe),
        ]
    )
