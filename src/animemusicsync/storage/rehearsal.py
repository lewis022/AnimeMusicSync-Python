"""Offline fault rehearsal only. Never accepts a network client or real approval."""

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Literal

from animemusicsync.policy import Action, Season, State, WriteScope, next_action

Scenario = Literal["cancel", "timeout", "unknown", "success", "conflict", "verified"]


def simulate(
    path: Path,
    scenario: Scenario,
    *,
    active: str = "simulation",
    approved: str = "simulation",
) -> tuple[Action, int]:
    scope = WriteScope(active, Season(2021, 4), "local-demo", ("sample",), "demo1")
    if active != approved:
        return Action.STOP, 0
    operation = f"{len(active)}:{active}:{scope.operation_id}"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS rehearsal (operation TEXT PRIMARY KEY, state TEXT, attempts INTEGER)"
        )
        db.execute(
            "INSERT OR IGNORE INTO rehearsal VALUES (?, ?, 0)",
            (operation, State.PREPARED.name),
        )
        state, count = db.execute(
            "SELECT state, attempts FROM rehearsal WHERE operation=?",
            (operation,),
        ).fetchone()
        if scenario == "cancel":
            db.execute(
                "UPDATE rehearsal SET state='PREVIEW' WHERE operation=? AND state='PREPARED'",
                (operation,),
            )
            return Action.STOP, count
        current = State[state]
        if scenario == "conflict" and current == State.PREPARED:
            current = State.NAME_CONFLICT
            db.execute(
                "UPDATE rehearsal SET state='NAME_CONFLICT' WHERE operation=? AND state='PREPARED'",
                (operation,),
            )
        decision = next_action(scope, scope, current, "cn")
        if decision == Action.READ_BACK and scenario == "verified":
            db.execute(
                "UPDATE rehearsal SET state='VERIFIED' WHERE operation=?",
                (operation,),
            )
        if decision != Action.WRITE:
            return decision, count
        # Commit before the simulated send. A crash leaves UNKNOWN, never PREPARED.
        db.execute(
            "UPDATE rehearsal SET state='UNKNOWN', attempts=attempts+1 WHERE operation=?",
            (operation,),
        )
        db.commit()
        if scenario == "timeout":
            raise TimeoutError
        if scenario == "success":
            db.execute(
                "UPDATE rehearsal SET state='SENT' WHERE operation=?",
                (operation,),
            )
        return decision, count + 1
