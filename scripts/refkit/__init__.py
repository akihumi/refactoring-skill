"""Mechanical checks for the refactoring skill.

Modules:
    catalog     -- reads the 100-entry catalog and the smell-to-technique table
    pyast       -- structural metrics for Python and JavaScript sources
    smells      -- locates the code smells that can be found from structure alone
    techniques  -- structural proxies that show whether a technique was applied
    api         -- public signature diff and per-function change scope
    execution   -- records and compares what a function does for fixed inputs
    sandbox     -- runs commands under macOS sandbox-exec
    report      -- checks the report format the skill prescribes
"""
