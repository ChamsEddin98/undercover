"""Work the queue, or named claims, from the command line.

uv run -m agent              works every waiting claim
uv run -m agent --cap 5      works at most 5 claims, and the rest stay waiting
uv run -m agent CLM-1005     works one claim with the claim agent alone
"""

import argparse
import sys

from agent import queue_agent
from agent.logs import LOG_FILE, log_to_file
from agent.main import waiting_claims


def main(args: list[str]) -> None:
    """Run the queue agent, or the claim agent on each named claim."""
    parser = argparse.ArgumentParser(prog="uv run -m agent")
    parser.add_argument("claim_ids", nargs="*", help="claims to work, one by one")
    parser.add_argument("--cap", type=int, help="the most claims a run works")
    options = parser.parse_args(args)
    log_to_file(LOG_FILE)
    for claim_id in options.claim_ids:
        print(f"{claim_id}: working")
        print(queue_agent.work(claim_id))
    if not options.claim_ids:
        cap = options.cap or max(len(waiting_claims()), 1)
        print(f"Working the queue, at most {cap} claims")
        print(queue_agent.run_queue(cap))


if __name__ == "__main__":
    main(sys.argv[1:])
