"""Validate an APEX JSON document from the command line."""

import argparse
import json
import sys

from . import CONTRACT_KINDS, load_contract


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document")
    parser.add_argument("--kind", choices=CONTRACT_KINDS)
    args = parser.parse_args(argv)
    try:
        document = load_contract(args.document, expected_kind=args.kind)
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps({"status": "VALID", "kind": document["kind"], "schemaVersion": document["schemaVersion"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
