# Release Procedure

Version 1.0.0 is prepared but not published. Publishing, tagging and GitHub
changes require owner review and approval.

1. Confirm `VERSION` contains exactly one version line. Do not duplicate the
   version in Python source; `assetlab.version` reads `VERSION`.
2. Update `CHANGELOG.md` with the release date and changes.
3. Run the laptop-side runner unit tests.
4. Run the full reference suite and current hardware acceptance suite on both
   workers from a staged snapshot.
5. Confirm each run manifest records a nonzero source digest, Blender 4.5.17 LTS
   and the expected exit code.
6. Confirm the suite reports 1,032 module assertions plus 19 integration
   assertions with zero failures per worker.
7. Inspect `git status`, `git diff` and ignored files. Confirm no generated
   assets, reports, logs, caches or credentials would be staged.
8. Review documentation, security implications and the absence of a license
   selection.
9. Only after owner approval: commit, tag `v1.0.0`, publish and deploy. Read-only
   deployment is BAL-002, not part of this release.

No release step in this repository should silently publish or modify GitHub
settings.
