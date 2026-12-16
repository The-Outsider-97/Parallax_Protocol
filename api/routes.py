"""Versioned local operator API, registered on the shared SLAI Router."""
from __future__ import annotations

from applications.tools.server import Request, Router, created, file_response, ok

from app.runtime import ParallaxApplication
from core.state import to_primitive
from core.actions import operations
from utils.pp_errors import APIRequestError
from . import contracts as c

PREFIX = "/api/v1"


def health(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    return ok(app.health())


def scenarios(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    return ok(list(app.scenarios()))


def list_matches(app: ParallaxApplication, request: Request):
    c.read_query(request, {"offset", "limit"})
    return ok(app.matches(
        offset=c.query_int(request, "offset", 0, 0, 1000000),
        limit=c.query_int(request, "limit", 25, 1, c.MAX_LIST_LIMIT),
    ))


def create_match(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"request_id", "scenario_id"})
    receipt = app.create(c.request_id(body), c.scenario_id(body["scenario_id"]))
    return created(to_primitive(receipt))


def get_match(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    # Only MissionView/Observation are serialized. Never serialize GameState,
    # SessionCheckpoint, private scenario data or private replay identity.
    view = app.view(c.match_id(request))
    data = to_primitive(view)
    data["operation_costs"] = {kind: to_primitive(op.cost)
                               for kind, op in operations(view.observation.tuning).items()}
    return ok(data)


def commit(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"request_id", "revision", "observation_token", "actions"})
    return ok(to_primitive(app.mutate(
        c.match_id(request), c.request_id(body), "commit", c.revision(body),
        token=c.observation_token(body), actions=c.actions(body),
    )))


def _revision_mutation(app: ParallaxApplication, request: Request, operation: str):
    body = c.read_object(request, {"request_id", "revision"})
    return ok(to_primitive(app.mutate(
        c.match_id(request), c.request_id(body), operation, c.revision(body),
    )))


def resolve(app: ParallaxApplication, request: Request):
    return _revision_mutation(app, request, "resolve")


def advance(app: ParallaxApplication, request: Request):
    return _revision_mutation(app, request, "advance")


def delete(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"request_id", "revision", "confirm"})
    if body["confirm"] is not True:
        raise APIRequestError("Deleting a mission requires confirm=true.")
    return ok(to_primitive(app.mutate(
        c.match_id(request), c.request_id(body), "delete", c.revision(body),
    )))


def forecast(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"revision", "observation_token", "actions"},
                         optional={"horizon", "max_hypotheses", "node_budget"})
    return ok(app.project(c.match_id(request), c.revision(body), c.observation_token(body),
                          c.actions(body), **c.forecast_options(body)))


def debrief(app: ParallaxApplication, request: Request):
    c.read_query(request, {"start_round", "limit"})
    return ok(app.debrief(
        c.match_id(request),
        start_round=c.query_int(request, "start_round", 1, 1, 201),
        limit=c.query_int(request, "limit", 5, 1, c.MAX_DEBRIEF_LIMIT),
    ))


def export_replay(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    mid = c.match_id(request)
    return file_response(app.export_replay(mid), f"parallax-{mid}.json", "application/json")


def competition_health(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    return ok(app.competition_health())


def competition_list(app: ParallaxApplication, request: Request):
    c.read_query(request, {"offset", "limit"})
    return ok(app.competition_list(offset=c.query_int(request, "offset", 0, 0, 1000000),
                                   limit=c.query_int(request, "limit", 25, 1, c.MAX_LIST_LIMIT)))


def competition_create(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"request_id", "scenario_id", "mode"})
    return created(app.competition_create(c.request_id(body), body["mode"], c.scenario_id(body["scenario_id"])))


def competition_view(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    return ok(app.competition_view(c.match_id(request)))


def competition_step(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"request_id", "revision"}, optional={"observation_token", "actions"})
    if ("observation_token" in body) != ("actions" in body):
        raise APIRequestError("Supply both human actions and observation token, or neither.")
    return ok(app.competition_step(c.match_id(request), c.request_id(body), c.revision(body),
        c.observation_token(body) if "actions" in body else None,
        c.actions(body) if "actions" in body else None))


def competition_forecast(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"revision", "observation_token", "actions"},
                         optional={"horizon", "max_hypotheses", "node_budget"})
    return ok(app.competition_project(c.match_id(request), c.revision(body),
        c.observation_token(body), c.actions(body), **c.forecast_options(body)))


def competition_cancel(app: ParallaxApplication, request: Request):
    body = c.read_object(request, {"request_id", "revision"})
    return ok(app.competition_cancel(c.match_id(request), c.request_id(body), c.revision(body)))


def competition_replay(app: ParallaxApplication, request: Request):
    c.read_query(request, set())
    mid, side = c.match_id(request), request.params.get("side")
    return file_response(app.competition_replay(mid, side), f"parallax-{mid}-{side}.json", "application/json")


def build_router() -> Router:
    router = Router()
    for method, path, handler in (
        ("GET", "/health", health),
        ("GET", "/competition-health", competition_health),
        ("GET", "/competitions", competition_list),
        ("POST", "/competitions", competition_create),
        ("GET", "/competitions/{match_id}", competition_view),
        ("POST", "/competitions/{match_id}/step", competition_step),
        ("POST", "/competitions/{match_id}/cancel", competition_cancel),
        ("POST", "/competitions/{match_id}/forecast", competition_forecast),
        ("GET", "/competitions/{match_id}/replay/{side}", competition_replay),
        ("GET", "/scenarios", scenarios),
        ("GET", "/matches", list_matches),
        ("POST", "/matches", create_match),
        ("GET", "/matches/{match_id}", get_match),
        ("DELETE", "/matches/{match_id}", delete),
        ("POST", "/matches/{match_id}/commit", commit),
        ("POST", "/matches/{match_id}/resolve", resolve),
        ("POST", "/matches/{match_id}/advance", advance),
        ("POST", "/matches/{match_id}/forecast", forecast),
        ("GET", "/matches/{match_id}/debrief", debrief),
        ("GET", "/matches/{match_id}/replay", export_replay),
    ):
        router.add(method, PREFIX + path, handler)
    return router
