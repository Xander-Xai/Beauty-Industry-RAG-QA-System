# Security Policy

## Scope

This repository is a **public reference implementation**. It exists to
demonstrate engineering design and to be reviewed and read by others.

It is not a production service operated on behalf of users, and it is not offered
as a hardened, audited, or certified product. Everything written below describes
what is present in this repository's code and tests — nothing more.

## Supported Branches

Security fixes are accepted against **`main` only**. It is the single supported
branch. Other branches are not maintained and receive no backports.

## Reporting a Vulnerability

**Do not open a public issue containing any of the following:**

- credentials of any kind (tokens, keys, passwords, certificates)
- real production data
- private corpus content
- an exploitable secret

Including those in a public issue publishes them. Even if you later redact the
issue, the content has already been exposed.

**Preferred route: GitHub private vulnerability reporting.** Use GitHub's
*Report a vulnerability* control (the *Security* tab → *Report a vulnerability*),
which opens a private advisory visible to the repository maintainer. Private
vulnerability reporting is enabled for this repository. This is the correct
channel for anything that could help an attacker.

If that control is unavailable, open a normal issue that contains **only** a
redacted description and no sensitive material; ask the maintainer to establish a
private channel before sharing details.

There is no guaranteed response time and no paid support SLA. Reports are handled
best-effort by the maintainer.

## Current Implemented Security Controls

These are the security controls that exist in this repository today and are
exercised by code or tests in the tree. They are described as implemented
mechanisms, not as guarantees.

| Control | Where |
|---|---|
| RS256 authentication (JWT signing/verification, fail-closed claim validation) | `auth/jwt_auth.py`, `common/auth.py` |
| Document-level RBAC (bitmask role/dept authorization) | `auth/bitmask_rbac.py`, `common/auth.py` |
| Role/dept cache partitioning (physical cache key separation) | `cache/redis_cache.py` |
| Trusted proxy handling (`X-Forwarded-For` client-IP resolution) | `api/routes_auth.py`, `app.py` |
| Production CORS requires explicit non-wildcard origins (development wildcard has credentials disabled) | `common/config.py` (`resolve_cors_origins`), `api/middleware.py`, `api-gateway/main.py` |
| Login rate limiting | `api-gateway/middleware/rate_limiter.py`, `api/routes_auth.py` |
| Authenticated metrics endpoint | `api/routes.py` (`/api/metrics`) |
| Structured audit logging (hashed queries, security-relevant fields) | `auth/audit_log.py`, `common/audit.py` |
| SHA-pinned GitHub Actions with scheduled dependency updates; security CI (dependency vulnerability scan + secret scan) | `.github/workflows/`, `.github/dependabot.yml` |
| Time-bounded, fail-closed `pip-audit` waiver for `CVE-2026-137940` on Pillow 13.0.0: expires 2027-01-10 and fails if `ImageMath` appears in any scanned path | `.github/pip-audit-waivers.json`, `scripts/security/run_pip_audit.py`, `.github/workflows/security.yml` |
| Retrieval prompt trust boundary (untrusted evidence confined to reserved delimiters) | `models/llm_client.py` |
| Retrieval-side prompt-injection signature scan (literal signatures after reranking, before the Evidence Gate; per-request, non-persistent, defense-in-depth only) | `retrieval/injection_scan.py`, `core/pipeline.py`, `core/run_report.py` |

Per-control evidence, the threat each control addresses, and the remaining gap for
each one are documented in
[docs/security-regression-coverage.md](docs/security-regression-coverage.md).

## Explicit Limitations

These are stated plainly so nothing here is read as a stronger claim than it is.

- **No security certification.** This project has not undergone SOC 2, ISO 27001,
  or any other formal security certification or audit. No such compliance is
  claimed or implied.
- **No production penetration testing.** No third-party or professional
  penetration test has been performed against this system. Do not treat it as
  penetration-tested.
- **The retrieval prompt trust boundary is not proof against prompt injection.**
  It confines untrusted evidence between reserved delimiters and states a
  data-not-instructions policy in the system message. That is a message-structure
  property only. It does not demonstrate, and cannot demonstrate, that a model
  will refuse instructions found inside retrieved content. There is also no
  ingestion-side content inspection or sanitization. A separate, bounded
  provenance-and-quarantine gate does exist (`offline/source_trust.py`, enforced
  at seal in `offline/validator.py`): it bounds *where* content may come from and
  refuses to **seal** an epoch that contains an unapproved import. It reads no
  document text and so classifies no document as benign. Activation is a separate
  manual step (`knowledge_version_epoch`); the query path filters by the active
  epoch and does not itself re-verify the seal, so the gate's guarantee holds only
  for the normal seal-then-activate lifecycle. PR #198 adds a retrieval-side
  literal-signature scan (`retrieval/injection_scan.py`) after reranking and
  before the Evidence Gate: it can flag, downweight, quarantine for the current
  request, or optionally refuse. Signatures are enumerated literals, so
  paraphrasing, translation or encoding can evade them; no false-positive rate is
  measured, actions are non-persistent, ingestion-side content scanning is still
  absent, and it is not prompt-injection immunity. See
  [security-regression-coverage.md](docs/security-regression-coverage.md) rows B,
  H and L.
- **The dependency waiver is not a vulnerability fix.** `CVE-2026-137940` in
  Pillow 13.0.0 is handled by a time-bounded, fail-closed waiver in
  `.github/pip-audit-waivers.json` enforced by
  `scripts/security/run_pip_audit.py`. It expires on 2027-01-10 and fails closed
  if the manifest is malformed/expired or if the forbidden symbol `ImageMath`
  appears in any scanned path. It does not make Pillow safe and does not weaken
  the gate; upgrade and remove the waiver once an upstream fixed release exists.
- **The retained microservice gateway is not a production authentication
  boundary.** `api-gateway/routers/auth.py` has known inbound-auth defects: it
  treats the `0x01` RD role bit as admin and never appends login attempt
  timestamps, so its login rate limit does not count attempts. The gateway is
  excluded from the default Compose stack and gated behind the explicit
  `experimental-microservices` profile in `docker-compose.microservices.yml`,
  which publishes no host ports for those services. Do not expose or rely on it;
  use the canonical monolith authentication path until those defects are fixed.
- **No ABAC.** Authorization is role/dept bitmask RBAC. Attribute-based policies
  are not implemented.
- **No enterprise SSO.** There is no SAML, OIDC, or enterprise identity-provider
  integration. Local JWT issuance is the only authentication path.
- **No KMS.** Keys are not held in a managed key-management service.
- **No comprehensive PII masking.** There is no systematic, comprehensive
  personally-identifiable-information detection or redaction across the system.

Each item above is a statement about this repository as it stands, not a roadmap
commitment.

## Further Reading

- [docs/security-regression-coverage.md](docs/security-regression-coverage.md) —
  what is deterministically covered, what is not, and each control's boundary
- [docs/repository-truth-audit.md](docs/repository-truth-audit.md) — claim-level
  verification status and known unverified gaps across the repository
