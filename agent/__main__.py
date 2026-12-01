"""Work claims from the command line, named or every waiting claim."""

import sys
from uuid import uuid4

from agent.main import run, waiting_claims


def main(claim_ids: list[str]) -> None:
    """Run the agent on each claim in turn and print its reply."""
    for claim_id in claim_ids or waiting_claims():
        print(f"{claim_id}: working")
        print(f"{claim_id}: {run(claim_id, f'{claim_id}-{uuid4().hex[:8]}')}")


if __name__ == "__main__":
    main(sys.argv[1:])
