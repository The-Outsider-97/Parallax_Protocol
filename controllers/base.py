"""The single controller contract, shared by reference and external policies."""
from __future__ import annotations

from typing import Callable

from core.actions import validate_batch
from core.observation import Observation
from core.state import Action
from utils.pp_errors import InvalidActionError, MatchStateError

Policy = Callable[[Observation], tuple[Action, ...]]


def decide(policy: Policy, observation: Observation) -> tuple[Action, ...]:
    """Fail closed on an invalid observation or policy batch.

    Host commitment still revalidates the authoritative snapshot. No fallback
    policy is selected here, and a valid explicit empty tuple is a pass.
    """
    if type(observation) is not Observation or observation.phase != "planning" or observation.outcome != "active":
        raise MatchStateError("Controllers require an active planning observation.")
    actions = policy(observation)
    if type(actions) is not tuple or any(type(action) is not Action for action in actions):
        raise InvalidActionError("Controller must return a tuple of Action records.")
    return validate_batch(observation, actions).actions
