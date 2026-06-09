# TODO List for apply_diff modifications

## Changes Required:
1. [x] Add --verbose flag to CLI arguments
2. [x] Modify _run_cmd function to accept suppress_output parameter
3. [x] Change ruff.out and pyright.out paths to /tmp
4. [x] Move ruff format to run before other validators when ruff is enabled
5. [x] Suppress validator outputs by default
6. [x] Add informative messages pointing to output files in /tmp
7. [x] Modify validation error handling to continue on errors
8. [x] Add final patching success message (even if validation has errors)

## Implementation Strategy:
- Start with CLI argument changes
- Then modify _run_cmd function
- Update _verify_selected function
- Add final success message in main function
