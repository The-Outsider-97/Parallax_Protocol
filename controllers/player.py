"""Human controller boundary.

The existing browser collects action batches and the authenticated match
service commits them through core.actions.validate_batch. Human input does
not need an artificial autonomous Policy or a second validation algorithm.
PvS/PvN orchestration will reuse that path in the competitive stage.
"""
