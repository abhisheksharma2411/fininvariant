# Held-out material policy

Nothing that would let a model or a person shortcut the test split is tracked
in git.

| Material | Location | Tracked? |
|---|---|---|
| Dev-split tasks: starter repo, public tests, manifest, requirement | `benchmark/tasks/<id>/` | yes |
| Dev-split evaluation seeds | derived from the public salt `fininvariant-dev-eval-v1` | yes (derivable) |
| Test-split tasks (starter repos, manifests, requirements) | `private/heldout/<id>/` | **no** |
| Test-split commitments (sha256 of each task bundle) | `benchmark/test_metadata/commitments.json` | yes |
| Test-split evaluation salt | `private/salts.json` | **no** |
| Reference solutions and fault patches, all splits | `private/reference/<id>.patch` | **no** |
| Family base implementations (correct services) | `private/families/` | **no** |

`/private/` is in `.gitignore`. `scripts/check_release.py` fails if any path
under `private/`, any `*.patch` under `benchmark/`, or any file listed in a
commitment is tracked.

The commitments let a later release prove that the test split did not change
after results were produced: publishing the bundles reproduces the hashes.

Release of held-out material is a project decision that has not been made. The
options (delayed release, private leaderboard, permanent hold-out) are listed
in docs/release_checklist.md.
