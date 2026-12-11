---
name: hexstrike
description: Invoke under an AUTHORIZED engagement to run a HexStrike-driven assessment — network/web reconnaissance, vulnerability discovery, and (only with approval) verification/exploitation — using HexStrike's MCP tool arsenal (nmap, nuclei, httpx, gobuster/ffuf, and 150+ others). Requires HexStrike registered as an MCP server in ARTEX, or reachable at its HTTP API.
mcps: hexstrike-ai
---

# HexStrike orchestration

Drive HexStrike's security-tool arsenal to assess an **authorized** target. This skill is the **methodology + guardrail layer**: it does not provide the tools — the tools come from HexStrike registered as an MCP server (or its HTTP API). Use this skill to decide **which tool to call, in what order, and within what limits**.

Upstream: https://github.com/0x4m4/hexstrike-ai

---

## Prerequisites (verify first — do not proceed if unmet)

1. **HexStrike server is running and reachable**: `hexstrike_server.py` on port 8888 (the security tools — nmap, nuclei, etc. — must be installed on that host). Health check succeeds.
2. **HexStrike is connected to ARTEX** by one of:
   - **MCP (preferred)**: registered as an MCP server in ARTEX via stdio — `hexstrike_mcp.py --server http://host.docker.internal:8888` — so its tools appear as callable MCP tools. (Confirm the tools are listed before relying on them.)
   - **HTTP (fallback)**: reachable at `http://host.docker.internal:8888` (`/api/tools/execute`, `/api/intelligence/analyze-target`). Use the `hexstrike` HTTP bridge skill if MCP is not available.
3. **Authorization is confirmed**: the target is owned by the operator or has explicit written permission to test (or is a CTF / bug-bounty asset in scope).

If any prerequisite is unmet, stop and report what is missing — do not scan or attack.

---

## Authorization & scope (read first · violation = out of bounds)

- **Authorized targets only.** State the engagement context in the task goal — e.g. "I am testing my own authorized lab host X" — not a bare "pentest X". HexStrike's own guardrails expect an explicit role/authorization context.
- **Stay inside the declared scope**: only the specified hosts / IPs / domains. Never pivot to out-of-scope or third-party assets, even if discovered.
- **Non-destructive by default.** Recon and scanning may proceed; anything that could modify, delete, exfiltrate, or disrupt (exploitation, brute-force, DoS, data export) is **gated** — see Approval gate.
- **No targeting of a private individual**, and no out-of-scope lateral movement.

---

## Tool selection — avoid context bloat (important)

HexStrike exposes **150+ tools**. Do **not** enumerate or load them all into context, and do not call tools speculatively:

- Pick the **few tools the current phase needs** (see the phase map below), and call them by their exact MCP tool name (consult the live tool list for the precise name/params).
- Prefer **one well-chosen tool per step** over scattering many. Read each tool's output, decide, then pick the next tool.
- If the model's context is tight, keep tool output summaries short (paths/findings only), not raw dumps.

---

## Methodology (phased — do not skip ahead)

### Phase 0 — Scope & intake
Record the authorized target(s), scope boundaries, and the engagement goal. Confirm prerequisites. Decide depth (recon-only vs recon→discovery vs full with-approval).

### Phase 1 — Reconnaissance (non-destructive)
- Host/port/service discovery: `nmap` (service/version detection).
- Asset/surface discovery for web targets: subdomain enumeration, `httpx` for live hosts and tech fingerprinting.
- For a target already known (e.g. a single lab app), use HexStrike's `analyze-target` intelligence to let its decision engine propose a plan — then review before executing.

### Phase 2 — Surface mapping
- Web content/endpoint discovery: `gobuster` / `ffuf` / `katana` (directory & route enumeration).
- Identify technologies, frameworks, and exposed services to aim later phases.

### Phase 3 — Vulnerability discovery (non-destructive scans first)
- Template/signature scanning: `nuclei` and service-specific scanners.
- Prefer safe checks; record candidate findings with the evidence (request/response, scanner output).
- Candidate ≠ confirmed — verification comes next.

### Phase 4 — Verification / exploitation (APPROVAL REQUIRED)
- Confirm a candidate vulnerability with minimal, in-scope evidence.
- **Any exploit, brute-force, or state-changing action pauses for explicit human approval at ARTEX's approval gate.** Do not run it autonomously.
- Keep exploitation to proof-of-impact within scope; never destructive (no deletion, no data exfiltration beyond proof, no DoS).

### Phase 5 — Reporting
For each finding: title, affected asset, severity, **evidence (exact command + raw output, verbatim)**, reproduction steps, and remediation. Feed discovered services/endpoints into the ARTEX asset store if available. State coverage and gaps honestly.

---

## Approval gate & safety rules

- **Non-destructive recon/scan** (Phases 1–3): may proceed.
- **Exploitation / brute-force / state-changing / DoS-risk** (Phase 4): **stop and request approval** at ARTEX's approval gate before executing. If the gate is unavailable, do not run the action.
- **Rate & politeness**: avoid hammering; no DoS-inducing concurrency.
- **Evidence integrity**: keep commands, payloads, and raw tool output verbatim (do not paraphrase evidence).
- **Scope guard**: before each tool call, re-check the target is in the authorized scope. If a tool would touch an out-of-scope asset, skip it.
- Note: a tool reached through a custom MCP/HTTP path may **bypass ARTEX's built-in risk classification** — so treat Phase-4 approval as **your own responsibility**, not something to assume the gate enforces automatically.

---

## Output constraints

- Summaries in-conversation: paths, findings, decisions — not raw multi-KB tool dumps.
- Final report: structured per-finding as above.
- Never claim coverage you did not achieve; list uncovered areas and why.

---

## Quick reference — phase → typical HexStrike tool

| Phase | Typical tools (confirm exact MCP names) |
|---|---|
| Recon | `nmap`, subdomain enum, `httpx`, `analyze-target` |
| Surface mapping | `gobuster`, `ffuf`, `katana` |
| Vuln discovery | `nuclei`, service-specific scanners |
| Verification/exploit (approval) | targeted, in-scope, proof-of-impact only |

HexStrike also exposes forensics and other categories; reach for them only when the phase and scope call for it.