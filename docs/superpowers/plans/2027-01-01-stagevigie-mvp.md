# StageVigie MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:executing-plans for sequential tasks. Steps use checkbox syntax.

**Goal:** A usable local browser dashboard for selecting public internship sources, viewing validated offers, and tracking them privately.

**Architecture:** Keep the existing CLI and parser, add a stdlib loopback HTTP server with a hardened explicit public-source reader, and static HTML/CSS/JS. Only a user-triggered POST scans; browser-local status never reaches server.

**Tech stack:** Python 3.10+, existing requests/feedparser/BeautifulSoup + transitive urllib3, HTML/CSS/JS.

**Spec:** Approved StageVigie mockup, direction artistique page 1: forest #122C2A, green #116049, mint #C6F096 and paper #F5F8F6; approved logo, dashboard, sources and filters, Discord instructions.

## Global constraints
- Base PR #1 HEAD 069114461db11f2c4666c723da0b8636d5e22260; no main merge or workflow activation.
- No new runtime dependency, no paid API, no webhook submission or secrets in UI.
- Bind IPv4 127.0.0.1 only, exact Host/Origin checks and fresh CSRF token for POST, static allowlist, no CORS, bounded inputs and network. Block private-address targets, including redirects.
- No active defaults, no network on GET, no seen state mutation, no demo offers mixed with real results.
- Source/filter config export contains only existing CLI keys, no webhook.
- Local candidate status persists per browser origin and not in repository.

## Review focus
- Malformed/oversized requests and unwanted browser origins: HTTP tests.
- Private DNS/IP, redirects, rebinding: pinned public address transport tests.
- Failed source vs valid empty result; duplicates and matching exclusions: integration tests.
- Accented content, unsafe markup/URLs: use existing parser tests, DOM textContent and link scheme validation.
- Demo, local tracking and config export: browser workflow smoke checks.

### Task 1: HTTP and scan engine
Files: src/main.py (optional reader and shared config validation), src/stagevigie.py, tests/test_stagevigie.py.
- [x] Write RED tests for validated scan returning offers + source status, no webhook or seen writes, exact server guard, large payload, public IP/redirect boundary.
- [x] Run tests against base and confirm RED.
- [x] Add validate_search_config(config), reader injection and scan(config) returning {sources, offers, truncated}; use existing Offer/matches_keywords and no seen file.
- [x] Implement make_server(port=8765): public assets allowlist, GET /api/session, POST /api/scan with strict headers + bounded JSON. Public reader pins globally routable addresses, no proxy/automatic redirects; bounded source time/body.
- [x] Run full unittest suite and commit.

### Task 2: UI
Files: src/stagevigie_web/index.html, app.css, app.js, logo.svg.
- [x] Add frontend markup checks and syntax test; render with static server.
- [x] Implement approved dashboard; explicit source add/remove and scan/test, local status/select/search, demo separation, config export and optional alert instructions.
- [x] Validate browser workflow if browser tooling available; no network to real sources during testing.
- [x] Run full suite and commit.

### Task 3: product handoff
Files: README.md, this plan.
- [x] Document commands for Windows/macOS/Linux, source limits, privacy, optional automation and limitations; no automatic alert activation.
- [x] Final full tests, syntax, Git diff check, review and commit.

## Verification ledger
- Task 1: RED (new module absent), GREEN scan/API guards and parser reuse; 35 tests after assets; subsequent bounded-reader RED 2 tests, GREEN 37 total.
- Task 2: approved logo SHA-256 verified; actual Chromium with local-only synthetic RSS and HTML fixtures: demo separation, export, scan, search, tracking persistence, keyboard focus, subset and stale result labels, 390px mobile overflow check, no browser page errors.
- Task 3: README launch and optional browser QA documented. No external sources or Discord contacted, no workflow or repository publication. Independent final review is performed by parent before remote action.
