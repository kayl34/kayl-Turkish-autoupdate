"""Hermes plugin entry: makes the skill known to the agent. The button and its backend are desktop/ and dashboard/."""
from pathlib import Path


def register(ctx):
    ctx.register_skill("kayl-turkish-autoupdate", Path(__file__).resolve().parent / "SKILL.md",
                       "Turkish language pack for Hermes Desktop: prepare, check, install and roll back updates.")
