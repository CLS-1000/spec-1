# @domain:   machine
# @module:   main
# @loc:      gh_main
# @status:   stable
# @depends:  spec1_api

"""SPEC-1 entry point — serves the canonical ``spec1_api`` app.

Usage:
    python -m spec1_core.main

Same as ``python -m spec1_api.main``, except that it loads ``.env`` first.
The legacy ``spec1_core.api`` app it used to serve was removed (CLS-1000
audit F-04/F-05); its unique routes now live in ``spec1_api``.
"""

from __future__ import annotations

from dotenv import load_dotenv


def main() -> None:
    load_dotenv(encoding="utf-8-sig")  # utf-8-sig strips PowerShell BOM if present

    from spec1_api.main import run

    run()


if __name__ == "__main__":
    main()
