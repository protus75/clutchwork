"""Record approval for the supplied ticket content."""
# clutch:meta
# schema: clutch.meta/1.0
# kind: test
# purpose: Record the approval for the ticket content that intake will commit.
# relates: [clutch/config.py, clutch/journal.py, clutch/tickets.py]
# owner: engine
# verified: bc1825a8
# hash: 31ebd0f3485b093792136dd5994551c594923f06ae1808753b34f51356abc9b7

import asyncio
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from clutch.caps import capability
from clutch.config import load_config
from clutch.git import Git
from clutch.journal import EventType, Journal
from clutch.requisition import review_input_identity
from clutch.runner import SPECS_DIR
from clutch.seams import SubprocessExec
from clutch.tickets import TicketInvalid, validate_ticket


def approve(repo, stem, clock):
    text = (repo / "tickets" / stem / "ticket.md").read_text()
    try:
        ticket = validate_ticket(stem, text, repo)
    except TicketInvalid:
        return
    data = text.encode()
    sha = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    config = load_config(None, cwd=repo)
    journal = Journal(config.state_dir, clock)
    events = journal.read()
    last = datetime.fromisoformat(events[-1].ts) if events else clock()
    journal._clock = lambda: max(clock(), last)
    git = Git(SubprocessExec(), env=os.environ, timeout=30)

    async def gather():
        coverage = config.state_dir / "coverage-map.json" if config.review.coverage_map is not None else None
        return await review_input_identity(repo, text, ticket, config, git, SPECS_DIR, coverage, events, tier=capability(ticket, events)[0])

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        identity = asyncio.run(gather())
    else:
        with ThreadPoolExecutor(max_workers=1) as pool:
            identity = pool.submit(lambda: asyncio.run(gather())).result()
    journal.append(
        EventType.SIGNAL,
        {"signal": "requisition_verdict", "verdict": "approve", "ticket_sha": sha, "provider": "fixture", "model": "fixture", "spec_version": "1.0", "input_identity": identity},
        ticket=stem,
    )
