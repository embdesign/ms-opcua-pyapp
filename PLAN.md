# PLAN — OPC UA Explorer

Status: **complete and maintained** (verified 2026-11-30). The scope described in §1 is implemented and
covered by tests, including the device-independent sequence runner for operator-written control workflows
(§6, delivered with engine, GUI, persistence, CLI and examples).

## 1. Delivered scope

| Area | Delivered |
|---|---|
| Connection & security | Endpoint discovery, **FindServers directory lookup** (LDS/GDS or any server, optional application-URI filter, advertised URL adoption), policy/mode selection without downgrade, anonymous/username/certificate identity, client certificate & key, **local client-certificate creation** (self-signed or CSR, application URI as subjectAltName, unencrypted key with mode 600, never overwrites), and a local pre-connect check of the selected pair (expiry, application URI, key match) that warns instead of blocking, explicit server-certificate approval, trust-store management (approved certificates, **CA anchors** and **CRLs**), a local **chain and revocation report** shown at review time, timeouts, connection profiles (no secrets), **Ctrl+C / *Copy all rows* on the advertised-endpoint table**, and an endpoint table that only ever shows the answer of the last *Discover endpoints* press (the previous rows are withdrawn while the new endpoint is asked, and a failed or cancelled discovery leaves the table empty with the reason) |
| Resilience | Automatic reconnect with exponential backoff (default on), explicit release on link loss when disabled, clear GUI states and diagnostics |
| Address space | Lazy tree from Root/Objects or any NodeId with a browse filter (reference type, direction, include subtypes, `NodeClassMask`), attributes and references panel, **Ctrl+C copies the selected rows of either panel as tab-separated text** (context menu: *Copy all rows*), explicit value read with `IndexRange`/`MaxAge`/`TimestampsToReturn`, **engineering units and value range** of the selected variable read from its `EngineeringUnits`/`EURange` properties, copy NodeId, search in a downloaded snapshot, session-local live-monitor markers |
| Download & export | Bounded graph traversal with namespace filter, depth/node budget, concurrency/batch size, continuation-point handling, progress/cancel; explicit value/description switches and a coverage report of what is and is not in the snapshot; JSON, CSV and NodeSet2 XML |
| NodeSet2 | Dependency closure (parents, supertypes, type definitions, encodings, type members, method argument properties), missing-dependency and unsupported-DataType reports, optional XSD validation |
| Headless export | `opcua-export` command (Qt-free): same download/NodeSet2 pipeline as the GUI, endpoint/scope/namespace/security options, JSON manifest, explicit certificate approval, exit codes for scripting |
| Live monitoring | One data-change subscription per session, in-place latest values, bounded notification log with `Export log…` (versioned JSON/CSV of the rows held), a trend chart of the selected node built from the notifications that arrived (receive-time axis, non-numeric values counted, bounded buffer that names what it dropped), pause/clear, add/remove while running, configurable intervals, optional `DataChangeFilter` (trigger + absolute/percent deadband), `SetMonitoringMode` (Reporting/Sampling/Disabled) and live interval changes by `ModifySubscription`/`ModifyMonitoredItems` |
| Events | One event subscription per session on explicit source nodes, server-driven field selection (BaseEventType or a named type), bounded event log with per-field detail and `Export log…` (versioned JSON/CSV of the rows held), add/remove sources while running, per-source StatusCode reporting, the five condition methods of the selected event (one confirmed `Acknowledge`, `Confirm`, `Enable`, `Disable` or `AddComment` call each, sent once), one unconfirmed `ConditionRefresh` call on the running subscription (never retried), stored-event reads (`ReadEventDetails` on one source, same filter and field mapping, rows marked *stored*, also `opcua-events --history`) and an on-demand **alarm summary** that reads each condition object's `AckedState`/`ConfirmedState`/`EnabledState`/`Retain` (also `opcua-conditions`) |
| Server status | One batched Read of ServerStatus (state, times, uptime, shutdown fields), the ServerDiagnostics summary, ServerCapabilities limits and this session's live-monitor view; optional null values are reported as not provided; **Ctrl+C / *Copy all rows* on both tables**. The same snapshot is available headlessly through `opcua-status`, and the tab's *Export snapshot…* writes that same document |
| History | `HistoryRead` of one variable with an optional From/To range, a value cap, raw values or one aggregate (average/minimum/maximum/count with a processing interval); continuation points are followed up to a fixed limit and released, values are decoded and sorted oldest-first, the numeric values are also drawn as a trend chart, and a non-historizing node is reported as such instead of as an error. One confirmed `HistoryUpdate` per request — insert/replace parsed values or delete a range on one node — after a preview, with a single send and a read-back that reports which requested timestamps are present (also `opcua-history --update`); the values of one read are exported as the same versioned JSON document and CSV columns `opcua-history` prints |
| Functional tests | 11 checks (discovery, session, namespaces, browse root/target, attributes, value read, subscription creation/notifications, latency, opt-in connection recovery), plus guarded single-target write and method-call checks (below); the same suite runs headlessly through `opcua-check` and writes the same JSON/HTML report |
| Node management | One confirmed `AddNodes` (an `Object` or `Variable` below a parent, server-assigned NodeId, read back) and one confirmed `DeleteNodes` (references deleted with the node, verified by reading it again) in the **Write & call** page, and headlessly through `opcua-nodes` (also for a `DisplayName`/`Description` write); admin-only on `UserRole.Admin` servers |
| Guarded operations | Interactive **Write & call** page (one confirmed write with read-back and optional verified restore, one confirmed `DisplayName`/`Description` write with read-back, one confirmed method call with the server's `InputArguments` and output, **one device-file read or write through a `FileType` object** — bounded, chunked, sent once per chunk, a write confirmed and followed by a bounded read-back prefix, also `opcua-file`) plus single-target write and method-call checks, DataType/ValueRank and `InputArguments` validation, explicit confirmation, optional restore, read-back verification |
| Reports | Versioned JSON and self-contained HTML reports with security configuration, environment, StatusCodes, durations, coverage limitations |
| Model comparison | `compare.py` (Qt/asyncua-free), the shared **Compare** tab and the `opcua-compare` command: structural comparison of two address spaces — namespace-URI identity, browse-path fallback for renumbered NodeIds, functional/strict/device tolerance (device adds write masks, historizing, sampling interval, permissions, a field-by-field `DataTypeDefinition` comparison and a field-by-field method-signature comparison), value comparison for named nodes or for every matched variable (`--compare-all-values`), ignore list, warnings for partial snapshots, versioned JSON/HTML reports, exit code 3 as a CI gate. Either side may be a saved file — a JSON export (`exporters/json_loader.py`) or a **NodeSet2 model file** (`exporters/nodeset2_loader.py`) — so a retired device stays comparable and a device can be checked against the model its vendor published. The tab paces the two downloads itself (concurrent Browse requests, nodes per request, wall-clock limit per side) so a throttling device is not mistaken for a different information model, and the comparison can be narrowed by namespace URI (the result names the excluded namespaces and counts the nodes it did not compare). Each side's start NodeIds are recorded in the result and in the document, and a warning is raised when the two sides were downloaded from different roots — a subtree only one side reached is a scope difference, not a device difference |
| Sessions & projects | Several independent sessions per window, shared trust store and asyncio loop; versioned project files (version 2) with per-session configuration and editor state, never secrets |
| Sequences | Operator-written sequence documents (`opcua-explorer-sequence` v1): preconditions, user-defined gate (acquire / verify / keepalive / release) and body (`write`, `expect`, `assert`, `ensure`, `call`, `delay`, `wait_until`), `${name}` inputs, dry run, browse-path addressing, run timeline, and the Qt-free `opcua-run-sequence` command |
| Demo & examples | Local demo server with a graph-shaped model; example JSON/CSV/NodeSet2 exports and sample reports |

## 2. Module map

```
src/opcua_explorer/
├── gui/            window shell, one workspace per session, tabs, Qt↔asyncio bridge
├── cli.py          opcua-export: headless NodeSet2 export (same services, no Qt)
├── opcua/          client service, security, browse, attributes, traversal, serialize,
│                   monitor, events (+ stored events), condition state, NodeSet2
│                   (+ validation), check support, test runner, guarded operations,
│                   write service, history (read + one update), type support, path
│                   support, sequence runner, shared UA names
├── exporters/      JSON and CSV writers, JSON snapshot loader, NodeSet2 loader
├── models/         plain dataclasses shared by every layer (one module per feature cluster)
├── config.py       settings, profiles, trust store
├── defaults.py     single definition of numeric defaults
├── project.py      versioned project documents
├── formatting.py   exporter formatting (Qt/asyncua-free)
├── operator_text.py safety confirmation and diagnostics text (Qt-free)
├── reporting.py    JSON/HTML reports
├── compare.py      structural comparison of two address-space snapshots (Qt/asyncua-free)
├── certificate_creation.py  local client certificate / signing request (pure, no Qt/asyncua)
├── sequence_document.py  read/validate *.opcua-sequence.json (Qt/asyncua-free)
├── cli_compare.py  opcua-compare: headless comparison (same services, no Qt)
├── cli_read.py     opcua-read: headless attribute read (Qt-free)
├── cli_monitor.py  opcua-monitor: headless data-change monitor (Qt-free)
├── cli_history.py  opcua-history: headless history read + one confirmed HistoryUpdate (Qt-free)
├── cli_conditions.py  opcua-conditions: headless alarm summary, condition state read on demand (Qt-free)
├── cli_write.py    opcua-write: headless guarded single write (Qt-free, --confirm)
├── cli_sequence.py opcua-run-sequence: headless run of a sequence document (Qt-free)
├── cli_certificate.py  opcua-certificate: local certificate / CSR creation (Qt-free)
├── logging_setup.py log bus and secret redaction
└── demo/           local demo server
```

Layer rules and the threading model are in `docs/architecture.md`. Working rules are in `AGENTS.md`.
Recent changes and verification history are in `HANDOFF.md`.

## 3. Verification

```bash
uv sync
uv run pytest -q                  # 1038 passed, ~8–15 min
uv run pytest tests/unit -q       # 761 passed, ~14 s
uv run ruff check src tests scripts  # clean
uv run mypy                       # clean; typing gate for the Qt/asyncua-free modules
uv run opcua-explorer             # launch the GUI
uv run opcua-export --help        # headless NodeSet2 export
```

All of these run in CI (`.github/workflows/ci.yml`): lint + typing, the unit suite on Python 3.11/3.12/3.13,
the full suite on Linux and the unit suite on Windows.

Integration tests start in-process demo servers on free loopback ports; GUI tests run headless
(`QT_QPA_PLATFORM=offscreen`). Windows paths are not executable on this Linux host.

## 4. Deliberate limitations

- Node management is one node per request, never a batch: no child check before a delete, no undo, no reference
  editing, and servers usually restrict it to administrators.
- Certificate creation is local only: one self-signed certificate or one signing request plus an unencrypted
  private key (mode 600). No CA, no GDS registration, no trust-list push and nothing installed on a server.
  The pre-connect check reports what is wrong locally (expiry, missing application URI, key mismatch) but
  never refuses a connection on its own: the server's StatusCode remains the verdict.
- Exported monitor and event logs are snapshots of the bounded tables (`Keep rows`), not recordings: the GUI
  buttons and `opcua-monitor`/`opcua-events --output` write the rows a front end holds, in the same versioned
  JSON or CSV, and never re-read the server for the export.
- Browse filters (reference type, direction, subtypes, `NodeClassMask`) are requests; the tree is a navigation
  aid and an export always uses the unfiltered hierarchical traversal.
- A value read's `IndexRange`, `MaxAge` and `TimestampsToReturn` are requests: the NumericRange is validated
  locally, but the server decides whether it slices, caches or returns the timestamps it was asked for.
- **An imported NodeSet2 file is a model, not a capture.** The loader reads the node elements, their comparison
  attributes and the reference graph (aliases resolved, inverse references normalised, UANodeSet schema defaults
  applied: ValueRank -1 and AccessLevel/UserAccessLevel = CurrentRead when absent — `ArrayDimensions` stays *not
  stated* instead, because a non-array Variable has none and the comparison treats that as an empty list). It has
  no timestamps, no
  connection and **no device attributes**, so the `device` tolerance reports them as not compared; values are
  decoded for built-in scalars and their 1-D arrays only, and structures/ExtensionObjects/StatusCodes are counted
  in the file's limitations instead of being compared as text. The XML is not schema-validated, and a document
  with a `DOCTYPE`/entity declaration is refused.
- **Trust is still a fingerprint decision; chains and CRLs are evidence.** `opcua/certificate_chain.py` reports
  offline whether a presented certificate chains to a CA anchor in the trust store and whether a loaded CRL
  lists it as revoked. It never accepts a certificate: only the approved fingerprint (or an explicit
  `--trust-server-certificate` / dialog confirmation) does that, and an imported anchor is deliberately not an
  approval. A missing, expired or wrongly signed CRL, and an issuer that is not in the trust store, are
  reported as unknown/incomplete — never as "not revoked" — the evidence is not re-checked after approval, and
  there is no CRL fetching, no delta CRL and no **OCSP** (a responder call the tool does not make).
- **OPC UA Part 6 ECC cannot be selected.** asyncua 2.1.0 (pinned; it is also the newest release) implements
  the RSA policies only, so an ECC-only endpoint is reported by policy name with that reason and `--policy`
  refuses an ECC name the same way. The client does not implement its own secure channel.
- Engineering units and the value range are the node's own `EngineeringUnits`/`EURange` **properties**, read once
  for the selected node (one Browse and one batched Read) and shown next to its value. Nothing is inferred, no
  unit conversion or scaling is applied, and a node that exposes neither shows neither; the properties are not
  part of a download or an export.
- The server directory is a lookup only: one `FindServers` call per request on a temporary unencrypted channel.
  Entries are unverified application descriptions; there is no multicast discovery, no `FindServersOnNetwork`,
  no `RegisterServer` and no automatic connection to a found application.
- Values are point-in-time reads; history is raw or one aggregate (no read-at-time, no modified history),
  and the server's historian decides what exists and in which order it is returned. Stored events are read with
  one `ReadEventDetails` per source. `HistoryUpdate` is one node per request — insert/replace values or delete a
  range, never a batch over nodes, never a retry, no undo — and servers usually allow it for privileged users
  only; the read-back is evidence, not proof that the historian kept the values. The History trend chart plots
  exactly the numbers of one read (no second read, no interpolation); non-numeric values are counted instead of
  plotted.
- Events are notifications; the condition methods are one-shot commands. Sources are subscription-only. One
  selected condition event can be sent to its own methods — `Acknowledge`, `Confirm`, `Enable`, `Disable` and
  `AddComment` — each one operator-confirmed method call under `operator-dialog` authority, plus one
  `ConditionRefresh` call on the running subscription (no dialog, because it stores nothing; its
  `RefreshStart`/`RefreshEnd` events are the only evidence). All of them are reachable headlessly through
  `opcua-events` (`--refresh`, `--acknowledge … --confirm`, `--condition-action ACTION --eventid … --confirm`).
  Condition **state** is read on demand from the condition object's own variables (alarm summary,
  `opcua-conditions`); the client tracks no transition history, never infers state from an event, never retries,
  never acknowledges automatically, and has no `ConditionRefresh2` or dialog creation. Stored events are read from
  the server and are not kept by the client.
- `EventNotifier` and the other details-only attributes are read for the selected node, not downloaded; the
  JSON/CSV snapshot format is unchanged and the tree does not mark event sources.
- Server status/diagnostics cover the standard status, summary and capability variables that the server
  provides. `GetMonitoredItems` is not called (the tab shows the client's own monitor view); there is no
  diagnostics-array detail and no aggregate computation.
- Data-change filters and intervals are requests: the server decides whether a deadband is honoured and which
  interval it uses. Filters are fixed for the lifetime of a subscription; intervals and the monitoring mode can
  be changed while it runs. The demo server accepts filters but does not implement deadband suppression.
- The Live monitor's trend is a view of the notifications that tab received, not a second subscription or a
  query: the x axis is the client's receive time, non-numeric values are counted instead of plotted, and the
  buffer follows *Keep rows* (5 000 points at most) and names how many older points it dropped.
- The functional suite covers one session, one browse root and one variable.
- Writes and method calls are single-target, opt-in and never repeated; no batch write, restore-all,
  scan or stress mode.
- Sequences are declarative documents, not scripts: no embedded language, one run per session at a time, a
  keepalive failure aborts between steps, and matrices/unions/optional-field structures are refused.
- Writes are typed from the server: built-in DataTypes, enumerations (by name or number) and structures with a
  readable `DataTypeDefinition`. Matrices, unions, optional-field structures and types without a definition are
  refused rather than encoded on a guess.
- Downloads and NodeSet2 exports contain what the session was allowed to browse; access-denied nodes
  and missing dependencies are reported, not hidden.
- NodeSet2 is an export of an existing session, not a model-authoring or merging tool. Attributes the XML
  exporter cannot write (`WriteMask`/`UserWriteMask`, `AccessRestrictions`, `RolePermissions`/
  `UserRolePermissions`, `Symmetric`/`IsAbstract` of custom ReferenceTypes, `IsAbstract` of custom DataTypes)
  and skipped `View` nodes are reported as limitations in every export.
- Sessions share one window and one asyncio loop; the shared **Compare** tab and `opcua-compare` compare two
  of them, but nothing is merged automatically, and the comparison is structural evidence for one identity and
  one point in time rather than an equivalence guarantee.

## 5. Deferred maintenance

- `opcua/nodeset2.py` (771 lines) remains the largest source module; its collector is one coherent
  algorithm, so split further only if a new concern appears.
- Broad `except Exception` handlers are deliberate boundaries (teardown, diagnostics for arbitrary
  server values); review individually rather than removing wholesale.
- Desktop behaviour has only been verified headless; a manual two-session run and a Windows run remain
  useful before a release.

## 6. Delivered: universal sequences (device control)

Goal: let an operator control a device that needs *ordered* operations (e.g. acquire a lock, change a
setpoint, read it back, release the lock) **without the application knowing any device, vendor or lock
protocol**. Every device-specific action is a step in a sequence document written by the operator; the
code enforces only mechanical rules.

### 6.1 Universal document

`opcua-explorer-sequence`, version 1 (`SEQUENCE_FORMAT` / `SEQUENCE_VERSION` in `models/`):

| Part | Content |
|---|---|
| `inputs` | Parameters substituted into step texts as `${name}`; values come from the document, the project or a CLI argument |
| `preconditions` | Steps that run before the gate; usually verification checks such as `assert` / `wait_until`, plus an optional `ensure` that may write a prerequisite |
| `gate` | Operator-defined `on` steps, optional `verify` step, optional `keepalive` step with interval and failure policy, and `off` steps |
| `steps` | The body: `write`, `expect`, `assert`, `ensure`, `call`, `delay`, `wait_until` |

Step kinds are fixed (`SEQUENCE_STEP_KINDS`); anything else is refused before the first request. A
`gate` is *not* a built-in lock: on one device it holds `call InitLock` / `call ExitLock`, on another
`write Lock=true`, and on a third it is absent. `keepalive` is a generic "repeat this step every N s"
(renewal, heartbeat, watchdog kick).

### 6.2 Mechanical guarantees (the only rules in code)

- The gate's `off` steps run in `finally`: after success, after a failed step, after a cancellation and
  after a keepalive-triggered abort. A refused/failed release is reported, never hidden.
- A gate `verify` step gates the body, so a refused acquisition aborts before the first write.
- Keeping a lease is the author's policy: `keepalive_on_failure` is `abort` (default) or `warn`.
- One run per runner at a time (`SequenceBusyError`); endpoint-wide exclusivity stays with the caller.
- No step is retried. A cancellation while a write or method call is in flight is reported as
  `outcome_unknown`, never as "failed".
- `dry_run` resolves every NodeId, DataType, ValueRank, `InputArguments` and `Executable` and sends
  nothing.

### 6.3 Work breakdown

1. **Engine (done)** — `models/` sequence dataclasses and statuses;
   `opcua/method_support.py` (server DataType/ValueRank, `InputArguments`, `Executable` read once);
   `opcua/write_service.py` (`prepare_write` → one write → read-back, one method call with validated
   arguments); `opcua/sequence_runner.py`; unit tests with a fake client.
2. **Guarded checks delegate (done)** — `check_write_target` / `check_method_call` call `write_service`
   (`prepare_*` + `send_prepared_*`), so only one write/call implementation exists; the check-specific
   reporting, StatusCode entries and messages are unchanged. The optional restore now also runs through
   `write_service.restore_value` (same one write + read-back), and every sending function requires an explicit
   `WriteAuthority`; `tests/unit/test_layer_boundaries.py` fails if a second send path appears.
3. **Value coverage (done)** — `value_parsing.py` keeps the built-in scalars; `opcua/type_support.py` adds
   enumerations (definition or `EnumStrings`/`EnumValues`, by name or number), arrays of enums, and structures
   with a `DataTypeDefinition` (nested structures, rank-1 arrays, encoded with `DefaultEncodingId`). Matrices,
   unions, optional-field structures and definitions that cannot be read are refused explicitly.
4. **Path addressing (done)** — `opcua/path_support.py` (`PathRequest` / `PathResolution`,
   `resolve_paths`, `parse_browse_name` for `Name` / `index:Name`) on top of
   `TranslateBrowsePathsToNodeIds`; `OpcUaService.resolve_browse_paths()` exposes it, sequence steps accept
   `node_path` + `path_root`, and only complete, unambiguous matches are accepted.
5. **GUI (done)** — `gui/tabs/sequences_tab.py`: document loader, `${name}` inputs, step preview, Run / Dry run /
   Stop, live run timeline, gate state and an operator-triggered **Release gate now**. Wired in
   `session_workspace.py`; **no armed state and no per-write dialog** — a write happens because a step asks for
   it and is read back. The project records the document path and inputs (project version 2, version 1 still
   loads).
6. **Persistence, CLI, docs (done)** — `sequence_document.py` (shared Qt-free parser), `cli_sequence.py`
   (`opcua-run-sequence`, exit codes 0/1/2, `--dry-run`, `--input`, `--json`), example documents, and updates to
   `README.md`, §1/§4 of this file, `docs/architecture.md`, `docs/api-verification.md`, `AGENTS.md`, `HANDOFF.md`.
   The command is not part of a PyInstaller bundle yet (`packaging/README.md`).
7. **Runnable demo suite (done)** — `examples/README.md` indexes six documents, each verified against
   `uv run opcua-demo-server --no-updates` on 2026-11-15: `demo-01-write-readback` (Double/String/array with
   read-back and tolerance), `demo-02-method-calls` (method NodeId, browse name, and both through a browse
   path), `demo-03-wait-and-optional` (`assert` precondition, `optional` `ensure`, two `wait_until` polls),
   `demo-04-gate-from-writes` (gate built from plain writes, `keepalive` with `on_failure: warn`),
   `demo-05-failure-handling` (`abort_on_failure: false`, exits 1 by design) and `demo-06-value-types`
   (String, DateTime, ByteString, array). Exit codes are 0 for all but demo-05.
   Verification found two real defects that are now fixed: comparisons bypassed the server-driven type
   resolution (an enum precondition failed with "DataType 852 is not supported"), and `ValueRank 0` was
   treated as a scalar although OPC UA defines it as "one or more dimensions" (asyncua-based servers report 0
   for array variables, so array writes were refused). The demo server's variables used by the demos are
   writable and `--no-updates` keeps their values static.

### 6.4 Deliberate limitations

- Sequences are declarative; there is no embedded scripting language and no arbitrary code execution.
- A keepalive failure aborts between steps, not inside a running `delay`.
- Values remain point-in-time elsewhere; there is still no batch write and no automatic retry.
- Whether a device honours a gate is device behaviour; the tool reports StatusCodes and read-backs, it
  cannot prove mutual exclusion.
