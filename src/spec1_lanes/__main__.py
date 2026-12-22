# @domain:   intelligence
# @module:   lanes_main
# @loc:      gh_main
# @status:   testing
# @depends:  spec1_lanes

"""``python -m spec1_lanes`` — the same command as ``spec1``."""

from spec1_lanes.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
