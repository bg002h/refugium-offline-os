# Follow-ups

Append-only; format: refugium-coordinator docs/followups-format.md.

- [stick-printing-tools-missing] status=open grade=I kind=supply owner=none filed=2026-12-21 src=agent-reports/build-stick-finalizer-1221.md repo=refugium-offline-os :: mr-sitting runs /usr/bin/lp, lpstat and cancel (moh_backups.rs:104) and the sitting-stick profile lists no CUPS package.
- [oos-profiles-case-not-in-ci] status=open grade=M kind=test owner=none filed=2026-12-21 src=agent-reports/review-stick-finalizer-1221.md repo=refugium-offline-os :: No CI job runs tests/accept.py profiles or components, so dropping an application from the sitting-stick profile passes CI.
- [oos-rootfs-installs-no-applications] status=open grade=M kind=supply owner=none filed=2026-12-21 src=agent-reports/review-stick-finalizer-1221.md repo=refugium-offline-os :: scripts/build-rootfs.py installs none of the profile applications and does not run check-inputs.py, so no step here places mr-finalize-sitting beside mr-sitting.
- [oos-design-draft-pinned-inputs] status=open grade=N kind=docs owner=none filed=2026-12-21 src=agent-reports/review-stick-finalizer-1221.md repo=refugium-offline-os :: W3-stick-design-draft.md:44 lists the pinned inputs without mr-finalize-sitting.
- [oos-profiles-bundle-dir-name] status=open grade=N kind=test owner=none filed=2026-12-21 src=agent-reports/review-stick-finalizer-1221.md repo=refugium-offline-os :: tests/cases/profiles.py names each bundle directory by its program count, so equal-sized sets end in FileExistsError instead of a FAIL line.
