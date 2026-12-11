# Changelog

All notable changes to **OPC UA Explorer** (`opcua-explorer`) are documented in
this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and
this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.4] - 2026-12-11

### Added

- **The Compare tab's namespace scope is picked from a checkbox list.** *Namespace scope → exclude these
  namespace URIs…* now has a **Choose…** button that opens `NamespaceScopeDialog`: one checkable row per
  namespace the selected sessions report (`[3] SitopProvider`) — and per namespace of a saved side, whose table
  is read in the background when the file is selected (`load_snapshot_file`, cached per path) — with *Check
  all*/*Check none* and a summary line. The answer is always **URIs**: a `[n]` index is session-local and a
  NodeSet2 file renumbers its namespaces, so excluding an index would hit the wrong nodes or none. A URI that
  no side reports keeps its own row, unchecking everything returns the mode to *all namespaces*, cancelling
  changes nothing, and *Choose…* waits (and says so) while a saved side's table is still being read instead of
  showing an incomplete list.
- **The comparison states each side's start NodeIds and warns when they differ.** `ComparisonResult` carries
  `reference_roots` / `candidate_roots`, taken from the new `AddressSpace.download_roots` — the scope a side was
  *requested* from, kept apart from the structural `roots` that a model file derives — so a saved JSON export and
  a live download are both covered. The document gains `download_roots` in its `reference`/`candidate` blocks
  (**version 4**), and `summary_text()`, the HTML report and the Compare tab headline name them. Comparing a
  live download from the default `i=85` (Objects) with a snapshot exported from `i=84` (Types) used to look like
  hundreds of node differences on one device; it now carries a warning that says a subtree only one side reached
  is a scope difference, not a device difference.
- **“No dimensions” is no longer reported as an unknown.** A non-array Variable has no `ArrayDimensions`: a
  device answers `BadAttributeIdInvalid`, a JSON export records `null` and a NodeSet2 file omits the attribute.
  `compare._attribute_differs()` treats those three as the same statement, so a NodeSet2 model compared with its
  device no longer produces one *not comparable* row per scalar variable (1007 rows on the lab device), while
  real dimensions are still compared exactly. `nodeset2_loader` documents that an absent `ArrayDimensions` stays
  *not stated* rather than being read as an empty list.
- **Namespace scope for the comparison.** `ComparisonConfig.excluded_namespace_uris` (Compare tab *Namespace
  scope*, `opcua-compare --exclude-namespace`) leaves whole namespaces out of **both** sides before matching, so
  a namespace's nodes can be neither *missing* nor *extra*. This is the only way to leave namespace 0 out: the
  download's `namespace_filter` always keeps it, and a saved file is never downloaded. The result always names
  the excluded URIs and counts the nodes that were not compared (`namespace_scope` in the document, since
  version 3), so “no difference found” states which namespaces it covers. It also makes a saved NodeSet2 model
  and a full JSON snapshot comparable: a NodeSet2 file never carries the namespace‑0 instances.
- **Download pacing in the Compare tab.** *Concurrent Browse requests*, *Nodes per Browse request* and a
  wall-clock *Time limit per download* are operator controls instead of fixed defaults. Lowering the first two is
  what makes a throttling device comparable: it answers `BadTooManyOperations`/`BadServerTooBusy` or times out,
  and one failed Browse marks every node of its batch as *not comparable*, which then looks like a difference in
  the model. The time limit applies to each side separately and is off by default; a side that exceeds it is
  discarded (`DownloadTimeLimitExceeded`, naming the side) and no comparison is produced, because a truncated
  side would report its unvisited nodes as differences.
- **Headless JSON and CSV snapshots.** `opcua-export --json FILE --csv FILE` writes the same downloaded
  address-space snapshot through the GUI's shared writers, alongside its NodeSet2 XML output. The new
  `--no-descriptions` switch provides the same content control as the Export page.

### Changed

- **The Compare page scrolls instead of squeezing its controls.** With the options row open and several warnings
  visible, a window around 1100×700 made Qt compress the grid *below* its minimum, so labels and spin boxes
  overlapped. The whole page now sits in a `QScrollArea` (the pattern the Write and Export pages already use);
  the action buttons and the status line stay outside it, the result splitter keeps a 280 px floor, and opening
  *Download & options* scrolls the row into view. Regression test:
  `test_gui_compare.py::test_the_settings_scroll_instead_of_squeezing_the_option_grid`.
- **The Compare tab leaves the working area to the result.** *Tolerance* and *Namespace scope* stay visible
  because they define what “equal” means; the start NodeIds, node budget, download pacing and the advanced
  comparison settings moved behind a **Download & options** toggle that names every value not at its default
  (`Download & options (concurrency 1, batch 10) ▸`), so a collapsed row can never shape a request silently.
  The namespace-URI field only appears for *exclude these namespace URIs…*; the option grid keeps its natural
  height with roomier row spacing (a short window shrinks the scrolling result table instead of squeezing the
  rows into each other), and the difference table shares its spare width between the path and attribute
  columns, so resizing the window no longer squeezes a column to nothing.

### Fixed

- **A second saved document can be chosen in the Compare tab.** The file dialog was opened from
  `currentIndexChanged`, which Qt does not emit when the entry that is already selected is chosen again — the
  operator had to switch a side to another source and back. The dialog now follows `activated`, so choosing
  *Saved JSON or NodeSet2 file…* again replaces the document; cancelling keeps the side that is in effect, and
  switching a side back to a session clears the document name from the entry.
- **A namespace-filtered download is reported as partial.** The comparison warned about cancelled downloads,
  hit budgets and inaccessible nodes, but a snapshot downloaded with a namespace filter was silently treated as
  a complete baseline — its missing namespaces then looked like differences in the other side. The recorded
  `TraversalConfig.namespace_filter` now produces a warning naming the selected namespaces.
- **NodeSet2 export tolerates a refused attribute.** Devices that answer `BadAttributeIdInvalid` for a standard
  attribute the XML exporter reads (`EventNotifier`, `IsAbstract`, `AccessLevel`, `UserAccessLevel`,
  `Historizing`, `Executable`, `UserExecutable`) no longer abort the whole export: the attribute is written with
  the UANodeSet schema default. A `Variable` that does not expose `DataType` — asyncua reads it through
  `read_data_type()`, so a non-conformant server aborts the export there too — is written with the `DataType`
  recorded during the download, or `BaseDataType` (i=24) when the server never exposed it. Every substitution is
  listed in the export limitations; attributes without any substitute still fail with the node and attribute
  named.
- **NodeSet2 export reports progress and can be cancelled.** The tree is now built node by node, so the status
  line advances through `Wrote 250/3242 node(s)` instead of showing one line for the whole run, and the Export
  page's *Cancel* button cancels the running export (it previously cancelled only the download while looking
  enabled during an export).
- **Honest download status on the Export page.** An interrupted download is now reported as *incomplete* —
  naming the recorded error, the nodes/references that were collected and the nodes that could not be
  browsed — instead of "Download complete.". A lost session also names the batch/reference bounds that avoid
  devices which close the connection on large Browse responses. The live counters are cleared when a new
  download starts and show the final totals when it ends.
- **GUI export dispatch.** Address-space JSON/CSV, functional-test JSON/HTML and comparison JSON/HTML exports
  now run their blocking writers through the asynchronous file-call API instead of trying to await their result
  objects. End-to-end tests now click each export path and verify the written document.
- **An empty NodeSet2 selection says why.** When no node outside namespace 0 was selected, the message now names
  the snapshot size, how many nodes lay outside namespace 0, and whether the download was cancelled, stopped at a
  limit or did not finish — instead of only reporting the refusal.
- **Export format documentation.** The JSON snapshot schema is documented as version 3 (versions 1 and 2 remain
  readable), and the headless JSON/CSV options are described explicitly.

## [0.1.3] - 2026-11-30

### Added

- **Compare method signatures field-by-field.** The `device` tolerance previously compared only a method's
  `Executable`/`UserExecutable` flags; its `InputArguments` were read on demand for the Write & call page and
  NodeSet2 export but never as part of a comparison. The download now reads every Method's `InputArguments`
  (name, DataType, ValueRank, dimensions, description) into a structured, JSON-safe form
  (`NodeRecord.method_arguments`, read with the device attributes) and the comparison compares them
  field-by-field. A method whose arguments cannot be read is recorded as unavailable rather than as an empty
  signature, so a comparison never mistakes "unreadable" for "takes no arguments".
- **Compare `DataTypeDefinition` field-by-field, not as text.** The `device` tolerance previously compared a
  node's `DataTypeDefinition` as a bounded JSON string, so two definitions that differed only in field order or
  whitespace looked different while a real field change could be hidden by the 600-character truncation. The
  download now keeps a structured, JSON-safe form of each `EnumDefinition`/`StructureDefinition`
  (`NodeRecord.data_type_definition`, read with the device attributes) and the comparison compares it
  field-by-field — enum `(value, name)` pairs, structure field name/DataType/ValueRank/dimensions. A side
  without the structured form (a NodeSet2 model file, an unreadable definition) still falls back to the bounded
  text, so a comparison is never silent. The JSON snapshot document is now `format_version` 3 (versions 1 and 2
  still load).
- **Compare every variable value, not only the nodes you name.** The comparison previously compared values only
  for nodes listed with `--compare-value` (or the Compare tab's *Compare values of* field). A new
  `--compare-all-values` flag (and a *Compare the value of every variable* checkbox on the Compare tab) compares
  the value of every matched `Variable`/`VariableType` — status, variant type and payload — with the same
  `--float-tolerance`. It implies `--values` on the download, and a value that is missing on one side is reported
  as a difference, never as equality. When a side was downloaded without values the result warns and compares
  only the values that are present, so a partial comparison is never silent.
- **Device files: read and write a `FileType` object.** A device that exposes a configuration or log file as an
  OPC UA Part 20 `FileType` object can now be read and written from the **Write & call** page and from a new
  headless `opcua-file` command. The methods are found on the object by BrowseName (an instance has its own
  method NodeIds, so no standard id is assumed), the transfer is `Open`/`Read`/`Close` or
  `Open(Write|EraseExisting)`/`Write`/`Close`, bounded to 1 MiB by default (4 MiB at most) in 8 KiB chunks, and
  sent once per chunk with no retry, no resume and no undo. A read stores nothing on the device and needs no
  dialog; a write is confirmed with its own text (`operator_text.file_upload_confirmation`) and reads a bounded
  prefix back afterwards as evidence, never as proof. `opcua/file_transfer.py` is the only module that resolves
  or builds `FileType` operations, and it sends every call through `write_service.prepare_call` /
  `send_prepared_call`. The demo server now exposes a `DeviceConfig` `FileType` object so both directions are
  covered by tests.
- **Method arguments are sent with the Variant type the server declared.** `prepare_call` used to hand asyncua
  the parsed Python values, so a `Byte`/`UInt32`/`Int32` parameter was encoded as `Int64` — asyncua's own server
  accepts that, a conforming device answers `BadTypeMismatch`. `PreparedCall.variants` now carries each argument
  as `ua.Variant(value, declared_variant_type)` and `send_prepared_call` sends those; the guarded checks, the
  Write & call page and the sequence runner all benefit.
- **The Server page can export its snapshot.** The one read-only `ServerStatus`/`ServerDiagnostics` snapshot the
  page shows was copy-only. **Export snapshot…** now writes it as the *same* versioned JSON document
  `opcua-status --json` prints — `exporters/status_log.py` owns it and `cli_status.py` now writes through it.
  JSON only, because a snapshot is a nested document (counters, capability limits, the not-provided and
  unavailable maps) rather than a row table, so it has exactly one representation. Nothing is re-read from the
  server, and a disconnect drops the snapshot and disables the button.
- **The History page can export the values it read.** The values of one `HistoryRead` could only be read off the
  table or copied by hand, although `opcua-history` writes them as JSON/CSV. **Export values…** now writes the
  values the table holds as the *same* versioned JSON document and the *same* CSV columns the command prints —
  `exporters/history_log.py` owns both and `cli_history.py` now writes through it, so the tab and the command can
  never describe the same read differently. The export is the result of that one read (the table's bound is the
  export's bound); nothing is re-read from the server, and clearing the table disables the button.
- **Copying rows out of the read-only tables.** `QTableWidget` copies nothing on Ctrl+C, so a selection of
  references could previously not be taken out of the app at all. The **Attributes** and **References** tables of the
  Address space page, the **Advertised endpoints** table of the Connection page and both tables of the **Server** page
  (status/diagnostics and the live-monitor view) now copy **every selected row and column** — headers included — as
  tab-separated text (Ctrl+C / Cmd+C, or *Copy selection* / *Copy all rows* in the context menu), so a reference list,
  an endpoint list or a diagnostics dump pastes straight into a spreadsheet or a ticket. The Address-space and Server
  tables now select whole rows and support Ctrl+A; the endpoint table stays single-selection because a row is what
  chooses the policy/mode, so it copies the current row and offers *Copy all rows*.
  The shape lives in `formatting.format_table_text()` (Qt-free, line breaks and tabs inside a cell are
  flattened so a value can never shift a column) and the view wiring in `gui/table_clipboard.py`, which is reusable
  for other read-only tables. A copy without a selection leaves the clipboard untouched.
- **NodeSet2 import: a model file as a comparison side.** The Compare tab and `opcua-compare` now accept a
  NodeSet2 model file (`.xml`, the format device vendors publish) wherever they accepted a saved JSON export, so
  "does the device implement the model it claims" is one command:
  `opcua-compare --reference-file device.NodeSet2.xml --candidate opc.tcp://device:4840`. The new
  `exporters/nodeset2_loader.py` (Qt- and asyncua-free, `xml.etree` only) reads every node element with the
  attributes the comparison uses, resolves `Aliases`, normalises inverse references to forward edges, applies the
  UANodeSet schema defaults (`ValueRank` -1, `AccessLevel`/`UserAccessLevel` = `CurrentRead` when absent) and
  decodes built-in scalar values and their 1-D arrays into the same JSON-safe shapes a live read produces.
  Both front ends share one dispatcher, `exporters.load_snapshot_file()` (`.json`/`.xml`, anything else refused).
  A file side stays a model and says so: no device attributes (the `device` tolerance reports "not compared"), no
  timestamps, no endpoint, structures/`ExtensionObject`s/`StatusCodes` counted in the file's `limitations` instead
  of being compared as text, no schema validation, and a `DOCTYPE`/entity declaration refused before parsing.
- **Certificate chains, revocation evidence and named ECC policies.** The trust store (document **version 2**,
  version-1 files still load) now also keeps the approved certificate itself plus **CA anchors** and **CRLs** an
  operator imported — none of which authorises a connection, because only the approved fingerprint does. The new
  offline `opcua/certificate_chain.py::inspect_certificate_chain()` builds the chain from the store's
  certificates (verifying every link with `verify_directly_issued_by`), reports `directly-trusted` / `chained` /
  `self-signed` / `incomplete` / `invalid`, and checks each certificate against the newest CRL whose issuer
  matches (signature checked with the issuer key, `nextUpdate` enforced, serial looked up), reporting `revoked`,
  `not-revoked` or an explicit unknown (`no-crl`, `crl-expired`, `crl-signature-invalid`, `issuer-unavailable`).
  The certificate review dialog shows the report next to the fingerprint and warns loudly when revoked; the
  **Trusted certificates…** window lists approvals and anchors, imports a CA certificate and loads or removes
  CRLs; the connection CLIs accept ad-hoc `--ca FILE` and `--crl FILE` (never persisted) and print the same
  sentence when they refuse or approve a certificate. No OCSP and no CRL fetching: both need network calls, so
  the report stays local and says what it could not check. OPC UA Part 6 ECC is **not implementable with
  asyncua 2.1.0** (verified: no `SecurityPolicyEcc*` class, also in the newest release), so an ECC endpoint and
  `--policy ECC_…` are now reported by policy name with that reason instead of as an unknown policy.
- **Engineering units and value range next to the value.** Selecting a Variable now also reads its own
  `EngineeringUnits` (an `EUInformation`) and `EURange` (a `Range`) **properties** — one Browse of its
  `HasProperty` references and one batched Read, through the new `opcua/engineering.py::
  read_engineering_context()` into `models.EngineeringContext` — and shows them as one *Engineering:* line under
  the value (`Engineering: °C · range -40 … 120` in the demo) plus `EngineeringUnits`/`EURange` rows in the
  attributes table, so `opcua-read --attribute EngineeringUnits|EURange` needs no second code path. Nothing is
  inferred: a node that exposes neither shows nothing, a property that exists but is unreadable keeps its
  StatusCode, a value of the wrong structure is reported as `DecodeError`, there is no unit conversion or
  scaling, and the properties are not read during a download or written into an export. The demo's
  `Temperature` now carries both properties (namespace 0, as Part 8 defines them) and the sample exports were
  regenerated.
- **CI gate and a typing gate.** `.github/workflows/ci.yml` now runs on every push to `main`/`devel` and every
  pull request: `ruff` plus `uv run mypy` in one job, the unit suite on Python 3.11, 3.12 and 3.13, the **full**
  suite on Linux (headless GUI and the in-process demo servers) and the unit suite on Windows. The Qt runtime
  libraries for the headless GUI runner moved into the reusable
  `.github/actions/install-qt-runtime` action, which `package.yml`/`release.yml` use as well.
  `mypy` is a dev dependency and `[tool.mypy]` pins the covered set to the modules that import neither asyncua
  nor Qt (`models/`, `exporters/`, `compare`, `reporting`, `trend`, `defaults`, `formatting`, `config`,
  `project`, `operator_text`, `sequence_document`, `certificate_creation`, `errors`, `logging_setup`), so the
  gate needs no stubs and stays meaningful. Four latent type findings were fixed to get there (a reused loop
  variable in `TestRun.summary_text`, a reused name in the comparison HTML, a too-narrow
  `AddressSpace.namespace_uri`, and un-narrowed JSON mappings in the snapshot loader); no runtime behaviour
  changed. Run it locally with `uv run mypy`.
- **Alarm summary and stored events.** The Events tab now reads a source's stored events with one bounded
  `ReadEventDetails` (`Event history ▸ Read stored events`, rows marked *stored*) and fills an **Alarm summary**
  table by reading each seen condition object's own `AckedState`, `ConfirmedState`, `EnabledState` and `Retain`
  on demand through the new read-only `opcua/condition_state.py`. Nothing is inferred from an event, no
  transition history is kept, no state is cached between reads, and a state the condition does not expose is
  shown as *not exposed* rather than as `False`. The stored-event reader reuses the live filter and field
  mapping, so a field has one name everywhere. Headless twins: `opcua-events --history` (no subscription) and
  the new `opcua-conditions` command (`--condition NODEID`, or discovery from condition events for
  `--seconds`), both Qt-free and read-only.
- **One confirmed `HistoryUpdate` on the History tab and in `opcua-history`.** Insert or replace stored values
  (`ISO=VALUE` entries, parsed with the server's DataType/ValueRank) or delete a From/To range on one node,
  after a type preview and the confirmation text from `operator_text.history_update_confirmation`. The single
  implementation lives in `opcua/history_service.py`, sends once under a keyword-only `WriteAuthority`, never
  retries, reports a service fault or per-operation StatusCode instead of raising, and reads the affected range
  back: `verified` only means the requested timestamps are present (or the deleted range is empty), never that
  the historian is guaranteed to keep them. `opcua-history --update insert|replace|delete … --confirm` is the
  headless twin (exit `3` for failed/unknown).
- **The client certificate is checked before connecting.** Only the *server* certificate was parsed so far, so
  an expired client certificate, a missing application URI in `subjectAltName` or a private key that does not
  belong to the certificate only appeared as the server's `BadSecurityChecksFailed`. `security.check_client_
  certificate()` (local parsing, no session) now reports those as problems and a certificate expiring within
  30 days as a warning; the Connection tab runs it on **Connect** through `AsyncRunner.submit_call()` and asks
  *Connect anyway?* with the text from `operator_text.client_certificate_warning`, keeping the findings next to
  the certificate fields. It never blocks silently and never changes what is sent — the server's StatusCode
  stays the verdict — and the CLIs print the same findings on stderr for `--client-certificate`/`--client-key`.
- **Export the Live monitor and Events tables.** *Export log…* on both pages writes the rows the table holds as
  a versioned JSON document (`format`/`format_version`, endpoint, rows) or as CSV, through the new pure
  `exporters/observation_log.py` (`write_observation_log()`); the same rows are written by
  `opcua-monitor --output FILE` and `opcua-events --output FILE`. It is the bounded table (`Keep rows`), not a
  recording: nothing is buffered beyond the table and nothing is re-read from the server for the export.
- **Create the client certificate locally, from the Connection page or headlessly.** Secured setup needed a
  certificate file that a first-time user usually does not have. **Client certificate && private key → Create
  certificate…** now writes either a **self-signed** client certificate or a **certificate signing request** for a
  CA, together with its private key: the new pure `certificate_creation.py` (`cryptography` only — now a runtime
  dependency) puts this application's URI into `subjectAltName` (asyncua rejects a certificate without it), sets
  `clientAuth` EKU and `BasicConstraints(ca=False)`, and reports the SHA-256 **of the file it wrote**. The dialog
  and `operator_text.client_certificate_confirmation` state what is *not* done: nothing is installed on a server,
  nothing is trusted, no CA is run, no session is opened; the key is unencrypted PKCS#8 PEM with mode `600`, and
  existing files are never replaced silently. The tab runs the generator through `AsyncRunner.submit_call()` and
  fills the certificate/key fields. The same operation is `opcua-certificate --application-uri … --common-name …
  --output-dir … [--mode csr] [--validity-days N] [--key-size 2048|3072|4096] [--overwrite] [--json]` (Qt-free,
  exit `0` written / `2` unusable request / `3` files exist).

- **The five condition methods of a selected event, not only Acknowledge.** One condition event can now be sent
  to its own `Acknowledge`, `Confirm`, `Enable`, `Disable` and `AddComment` methods from the Events tab
  (**Acknowledge…**, **Confirm…**, **Enable…**, **Disable…**, **Add comment…**). All five take the same
  arguments — the event's `EventId` (ByteString) and the operator's comment (LocalizedText) — and are one
  confirmed call each through the single write path (`write_service.condition_action()`, which replaces
  `acknowledge_condition()`), resolved below the condition node by their standard browse name, never retried.
  `models.CONDITION_ACTION_METHODS` / `CONDITION_ACTION_LABELS` own the vocabulary, and
  `operator_text.condition_action_confirmation` / `condition_action_result_text` state what each method does and
  does not do (a confirmation is not an acknowledgement, a disabled condition still exists, a comment changes no
  state). The client keeps **no condition state** — it tracks no `AckedState`/`ConfirmedState`/`EnabledState` and
  never decides which method is legal next; the server's refusal is reported, and a method the condition does not
  expose is reported as missing before anything is sent. `opcua-events` gained
  `--condition-action acknowledge|confirm|enable|disable|comment --eventid HEX --condition NODEID --confirm`
  (`--acknowledge EVENTID` stays as the shortcut); an incomplete, unconfirmed or unknown action still exits `2`
  before connecting.

- **Live trend on the Live monitor.** Selecting a monitored item now draws its numbers in a chart under the item
  table (`gui/trend_chart.py`, the same widget the History tab uses; the new pure `trend.append_live_point()`
  fills the series as notifications arrive). It is a view of what that tab already received — no second read, no
  sorting, no interpolation — plotted on the client's **receive-time** axis, because a live notification may
  arrive without a source timestamp and mixing the two clocks would draw a shape the server never produced.
  Values that are not a single number (arrays, structures, text that does not parse) are counted in the caption
  instead of plotted, a non-Good StatusCode keeps its value and is marked, the buffer follows *Keep rows* but is
  capped by `defaults.MAX_LIVE_TREND_POINTS` (5 000) and the caption names how many older points are not drawn.
  Redraws are coalesced by a 250 ms timer so the paint cost cannot follow the notification rate; **Pause** freezes
  the log only (the chart keeps following the arriving values) and **Clear notifications** drops the chart with
  the log, because it is the same set of values.

### Fixed

- **CI lint job could not find `ruff`.** The `dev` dependency group did not declare `ruff`, so
  `uv sync --locked` never installed it and the workflow's `uv run ruff check src tests scripts` failed with
  `Failed to spawn: ruff` (the local docs used the ephemeral `uvx ruff`, which hid the gap). `ruff>=0.17` is now
  a dev dependency, `uv.lock` is updated, and the docs use `uv run ruff` to match CI.

- **The unit-test job imported Qt and failed without the Qt runtime libraries.** Two `tests/unit` modules pulled
  in PySide6: `test_server_directory.py` imported `split_uris` from the FindServers dialog (whose package
  `__init__` eagerly imports every tab), and `test_cli_registration.py` imports every `[project.scripts]` entry
  point, including the desktop `opcua_explorer.gui.app:main`. On the `ubuntu-22.04` unit runners that lack
  `libEGL.so.1` both failed with `ImportError: libEGL.so.1`. `split_uris` is a pure text helper, so it now lives
  in the Qt-free `formatting.py` (the dialog imports it from there), and the registration test skips the desktop
  entry point when `PySide6.QtGui` cannot be imported — the full-suite job (Qt installed) still verifies it. The
  unit suite is Qt-free again, as the CI comment and `AGENTS.md` state.

## [0.1.2] - 2026-11-22

### Added

- **`device` comparison tolerance: compare what tells two devices apart.** A structural comparison
  could not see write masks, `EventNotifier`, `Historizing`, `MinimumSamplingInterval`, abstract/symmetric
  flags, `DataTypeDefinition`, access restrictions or role permissions, because no snapshot contained
  them. `TraversalConfig.include_device_attributes` (Export tab *Include device attributes*, 
  `opcua-export --device-attributes`, implied by `opcua-compare --tolerance device`) now reads them into
  `NodeRecord.device_attributes`, `opcua/attributes.py::device_specs_for` keeps every attribute read
  exactly once, and the JSON document stores them (`format_version` 2; version 1 files keep loading).
  The tolerance ladder is now `functional` → `strict` (display text) → `device` (device attributes), and
  a comparison whose snapshots were downloaded without them reports
  `device_attributes_compared: false` plus a warning instead of claiming equality.
- **The comparison reports reference edges it could not compare.** An edge whose source or target is
  not part of that download was dropped silently, so a reference that existed on only one device but
  pointed outside the downloaded subtree was invisible. `ComparisonResult.reference_edges_not_compared`
  now counts them (per side, in `summary()`), a warning names them and suggests downloading a wider
  scope, and the HTML report shows the count as a note rather than as a difference.

- **Headless `opcua-check` command.** The Tests tab's suite over the same `run_functional_tests()` call, with the
  same JSON/HTML report writers: read-only by default (`--include-recovery` adds the disruptive reconnection
  check), `--include-writes --confirm --write NODEID=VALUE [--restore]` / `--call OBJECT|METHOD|ARGS` add the
  guarded checks for explicitly named targets, and it exits `3` when a check failed so a CI job reads the verdict
  from the exit code. `--json` prints the run's canonical document (not a second format).
- **Keyboard navigation for the two navigation levels.** **View → Next page / Previous page**
  (`Ctrl+PgDown`/`Ctrl+PgUp`) walk the ten pages of the visible session, and **Next session / Previous session**
  (`Ctrl+Tab`/`Ctrl+Shift+Tab`) walk the open sessions while skipping the shared tabs; both wrap around.
- **Headless `opcua-status`, `opcua-nodes` and `opcua-directory`.** The last three GUI-only actions now have a
  Qt-free twin: `opcua-status` prints the Server tab's one-shot ServerStatus/diagnostics snapshot (`--limits-only`,
  `--json`); `opcua-nodes` performs one `AddNodes`, one `DeleteNodes` or one `DisplayName`/`Description` write per
  invocation and refuses without `--confirm` (one node, no batch, no undo, exit `3` when the server refuses);
  `opcua-directory` prints what a discovery endpoint advertises with one `FindServers` call, opening no session.
  With them, every capability of the GUI is reachable headlessly.
- **`AttributeWriteOutcome` gained `summary_text()`/`to_dict()`**, so the attribute-write result prints and
  serialises like every other outcome record instead of needing a special case.
- **Drift guard for the headless front ends** (`tests/unit/test_cli_registration.py`): every `cli_*.py` needs a
  `[project.scripts]` entry point and vice versa, every entry point must resolve to a callable `main(argv)`, and
  every command must be named in `README.md` and `AGENTS.md`. It found `opcua-check` undocumented while it was
  being written, which is exactly the drift it exists for.
- **Headless `opcua-events` command.** The Events tab's counterpart over the same services: one event
  subscription (default source: the Server object) with the same server-side filtering (`--event-type`,
  `--select`, `--min-severity`), events printed as text or as JSON lines until `--count`/`--seconds`, and both
  condition actions — `--refresh` sends one `ConditionRefresh` and reports whether `RefreshStart`/`RefreshEnd`
  arrived, `--acknowledge EVENTID --condition NODEID --confirm` sends one `Acknowledge` call (without `--confirm`
  it exits `2` before connecting and sends nothing). The JSON objects carry the EventId and condition NodeId, so a
  condition found by one run can be acknowledged by the next. Exit codes match the other read commands (`3` when
  no event arrived and no condition action was asked for).

- **The project file remembers which page a session was on.** `ProjectSession` g
ained an optional
  `active_page` (`format` 2, extra key), so reopening a session continues on the p
age the operator was
  working on instead of always starting at Connection. Files without the key keep
 loading unchanged, and an
  unknown page title falls back to the first page.
- **Recent-endpoint picker on the Connection page.** `AppSettings` keeps the last
 ten successfully connected
  endpoints (`recent_endpoints`, newest first, deduplicated) and the Connection p
age offers them in a combobox
  next to the URL field. Selecting one only fills the field - it never connects,
 never discovers and sends
  nothing - and the picker is disabled while the list is empty.
- **Local filter box for the loaded address-space rows.** A "Filter loaded rows…
"
  field next to the browse filter hides the rows already in the tree whose name d
oes not match and keeps
  their ancestors visible. It browses nothing, so the status line states that unl
oaded branches are not
  searched (Search/Find remains the whole-address-space path), a branch loaded wh
ile the filter is active
  obeys it immediately, and the start node itself is never hidden - otherwise the
 filtered tree would look
  like an unloaded or childless node.

### Fixed

- **Discover endpoints no longer asks for a client certificate.** The tab validated the collected settings with
  `require_server_certificate=False`, which still demanded a client certificate and key, so after clicking a
  *secure* row of the endpoint table (a read-only action that only copies the policy/mode) the next **Discover
  endpoints** press failed with *A secure connection requires a client certificate* — although `GetEndpoints` runs
  on a temporary `SecurityPolicy#None` channel and needs neither certificate, key nor identity.
  `ConnectionSettings.validate()` now takes `require_client_credentials` (default `True`), `_start_discovery()`
  uses `require_server_certificate=False, require_client_credentials=False`, and **Connect** keeps the strict
  check. Test: `test_gui_workflows.py::test_discovery_needs_no_client_certificate_but_connect_does`.
- **The advertised-endpoint list no longer outlives the request that produced it.** Discovering
  `opc.tcp://a:4840` and then discovering `opc.tcp://b:4840`, which did not answer, used to leave A's rows in the
  *Advertised endpoints* table under the *Error* chip — a policy, mode, security level and certificate
  fingerprint of a server that was never asked for B. A **Discover endpoints** press now withdraws the previous
  rows while the new endpoint is asked (the hint says which URL is being read), a success fills the table, and a
  failure leaves it empty with a hint naming the URL it tried. Clicking a row can therefore never set the
  policy/mode from another server's list. A live session keeps its diagnostics (only the discovery view is
  cleared) and cancelled discovery has its own hint. Test:
  `test_gui_workflows.py::test_discover_replaces_the_endpoint_list_with_its_own_answer`.
- **Cancel on the Connection page restores the idle state.** The runner drops the callbacks of a cancelled task,
  and the tab never observed the cancellation signal, so a cancelled discovery or connect left the status chip on
  "Discovering endpoints…" with the buttons disabled until another operation was started.
- **Attribute reads that were thrown away are kept.** `Executable`/`UserExecutable` were read for every
  method and then dropped because `NodeRecord` had no field for them; any device attribute read for the
  details panel had the same fate. `apply_attributes_to_record` now stores every attribute without a
  modelled field in `device_attributes`, and a refused one still lands in `unavailable` (test:
  `test_attributes.py::test_attributes_without_a_modelled_field_are_kept_as_device_attributes`).
- **A dropped live-monitor subscription is reported, not mis-encoded.** asyncua recreates a subscription the
  server has forgotten and briefly leaves its id as `None`; a following *Apply intervals* packed that `None` into
  `ModifySubscription` and raised `struct.error: required argument is not an integer` from inside the library.
  `LiveMonitor.set_publishing_interval` now refuses with `MonitorNotActiveError` ("the server no longer knows
  this subscription … start monitoring again") and sends nothing, which is what the operator needs to know.
- **The refresh observation window follows the publishing rate.** After a `ConditionRefresh` the client
  waited a fixed 2 s for `RefreshStart`/`RefreshEnd`, which is less than two publishing cycles when the
  subscription publishes slowly and was missed altogether on a loaded host. The window is now
  `max(3 s, 3 × publishing interval)` and the reported detail names the window and the interval, so a
  missing event stays a reported observation rather than a wrong verdict.
- **Address-space reload could look finished while it was still running.** A browse result
  belonging to a replaced tree cleared the in-flight marker of the *new* browse, so a filter
  change made right after another one could leave the tree unloaded and the page silent about
  it. A stale result now only drops itself, the completion status names the filter the result
  was produced with (`7 child node(s) read from ns=2;s=Line1 with Hierarchical references,
  Forward, Variable.`), and `tests/integration/test_gui_browse_filters.py` waits for the root's
  loaded flag instead of for an empty tree — an empty tree is also what a browse in flight
  looks like, which is what made that test report a wrong "Organizes returns nothing"
  expectation and fail intermittently under load.

### Changed

- **Layout: working area first.** The description at the top of every page is now one line (`TabNotice`); the
  full text is its tooltip and **View → Show tab descriptions** (persisted as `show_tab_descriptions`), which
  recovers 30–100 px of height on the read pages. The Events tab's server-side filter and the History tab's
  aggregate/interval/value cap moved into collapsible **Filter** / **Options** rows whose button names whatever
  is in effect (`Filter (severity ≥ 10) ▸`), and the action they belong to names them in its status line, so a
  hidden row can never be forgotten.
- **Tab order follows the on-site workflow**: Connection, Server, Address space, Live monitor, Events, History,
  Write & call, Tests, Sequences, Export. Server status (the first thing to check on a device) moved up from
  eighth, and Export moved last because it is a reporting step.
- **No silent stale target.** Every page that acts on a node (History, Events, Write & call, Export, Tests) shows
  a `SelectionMarker` next to its target field: hidden while the field matches the address-space selection, and a
  warning naming both NodeIds as soon as it differs. Each page keeps its own target — watching one node while
  writing another stays legitimate — and the marker never changes what is sent.
- **Server and Write & call use their space better.** The Server tab's status and monitored-item tables sit in a
  splitter instead of the second table having a fixed 150 px cap, and the Write & call page is laid out in two
  columns with its status line as a fixed footer, so all four confirmed actions are reachable at the minimum
  window size without scrolling.
- **`TraversalConfig.follow_subtypes` is now honoured.** The field was stored in every export document and
  restored by the snapshot loader while the downloader hardcoded `include_subtypes=True`, so a saved bound never
  shaped a request. The download passes the configured value to `browse_many`, and
  `tests/unit/test_traversal.py` asserts the bound reaches the browse call. The default stays `True`, so no
  existing download changes.

### Removed

- **Settings field `credentials_in_profiles`** — persisted as a constant `False` and never read; the rule it
  named is enforced where it matters, by `assert_no_secrets()` in `ConnectionProfile.to_dict()`. Older settings
  files keep loading (unknown keys are ignored).
- **Code nothing called**: `OptionsRow.add_layout` / `is_visible` / `active_summary`,
  `SecretRedactor.forget_all` / `secret_count`, `logging_setup.get_redactor()`,
  `theme.ACCENT_DARK` / `theme.SUCCESS` / `theme.WARNING` and the write-once `ProgressPrinter._last_written`.
  They documented a surface that had no caller; `uvx vulture src/opcua_explorer --min-confidence 70` now reports
  nothing (at 60 % only Qt overrides and the demo server's framework hooks remain).
- **Invalid documentation claims**: the maintenance notes claimed 626/633/472 tests (now 796 = 583 unit + 213
  integration), a fixed 2 s refresh window, `nodeset2.py` as the largest module (it is `write_service.py`) and a
  longest-test list naming a file that no longer exists; `docs/architecture.md` said node management was out of
  scope although `opcua/node_management.py` implements it.

- **History trend chart.** The History tab now draws the numeric values of one history read above the table
  (`gui/trend_chart.py` paints it, the new pure `trend.py` extracts it): a time axis when every value has a
  timestamp and row order when one does not, a hover readout, and a summary that names how many values were
  not plotted because they are not single numbers. It is a view of that one result — no second read, no
  interpolation and no resampling. `opcua-history --sparkline` prints the same series as one line of text.
- **`ConditionRefresh` on the running event subscription.** The Events tab gained **Refresh conditions**, which
  asks the server once to publish the conditions it already retains. `write_service.refresh_conditions()` sends
  the single standard method call (`i=3875` on the ConditionType object, subscription id as the only input) and
  `LiveEvents.refresh_conditions()` reports the call outcome plus whether the server's `RefreshStart`/
  `RefreshEnd` events arrived. No confirmation dialog (it stores and changes nothing), never retried, no
  `ConditionRefresh2`. The demo server now binds the standard condition methods.
- **Aggregate history reads.** `HistoryConfig` gained `aggregate` (average/minimum/maximum/count) and
  `processing_interval_ms`; `history_service.build_history_request()` then sends `ReadProcessedDetails` with the
  standard aggregate NodeId and `UseServerCapabilitiesDefaults = True`. Both From and To are required. The
  History tab gained an **Aggregate** selector and **Interval** field, and `opcua-history` gained `--aggregate`
  / `--interval`. A server without aggregate support (including the demo historian, which answers
  `BadNotImplemented`) is reported with its StatusCode and a hint.
- **Headless `opcua-write` command.** One variable, one value: preview (DataType/ValueRank + parsed text), then
  send only with `--confirm`, one write, read-back, optional `--restore` as one further verified write. Without
  `--confirm` nothing is sent (exit `2`); a failed or unverifiable write exits `3`; there is no retry or batch.
- **Headless `opcua-history` command.** One raw `HistoryRead` for one variable with `--from`/`--to` (ISO-8601),
  `--max-values`, and text, versioned JSON or CSV output. Exit codes match the other read commands (`3` for a Bad
  HistoryRead status).
- **Headless `opcua-read` and `opcua-monitor` commands.** `opcua-read` reads Value (or a named attribute) from one
  or more nodes with text or versioned JSON output; `opcua-monitor` runs one data-change subscription for a
  bounded time/count and prints each notification as text or JSON lines. Both reuse the shared connection,
  identity and certificate-approval helpers, never write, and are Qt-free. The shared connection/output argument
  groups moved into `cli.add_connection_arguments()` / `add_output_arguments()`.
- **Server-side event filtering.** `EventConfig` gained `select_fields` (extra EventType properties, with
  `index:Name` support) and `min_severity`; `event_service.build_event_filter()` builds an `ua.EventFilter` with
  the standard fields plus the extras and an optional `Severity >= n` WhereClause, and every source subscribes
  with it. The Events tab exposes **Extra fields** and **Min severity**; the filter is fixed when the subscription
  starts. Low-severity events are dropped by the server, not by the client.
- **Event subscriptions** (`opcua/event_service.py`) — one event subscription per session on explicitly added
  source nodes. The source's `EventNotifier` is monitored through `Subscription.subscribe_events`, so the
  server's event type decides which fields are requested (`BaseEventType` by default, a named custom type on
  request). Every selected field is reduced to bounded text in the asyncio thread and delivered as a plain
  `EventNotification`; a source that cannot publish events (no `EventNotifier`, unknown NodeId, unsupported
  service) is reported as a rejected `EventSourceInfo` with its StatusCode instead of aborting the subscription.
  Reconnect rebuilds the subscription, and stopping or disconnecting deletes it.
- **Events tab** — one page per session: add/remove event sources (the Server object `i=2253` is offered by
  default), choose the event type and publishing interval, then read a bounded event log (received time, event
  time, severity, type, source, message) with a per-field detail view for the selected event. Its only action is
  a confirmed condition acknowledgement (below); plain event monitoring publishes notifications only.
- **Demo server events** — `opcua-demo-server --event-interval SECONDS` publishes a demo event on the Server
  object at that rate (off by default), so an event subscription can be exercised locally and in tests.
- **Complete standard attributes in the address-space panel** — the details panel now reads and shows every
  standard attribute of the selected NodeClass: `EventNotifier` (decoded to `0 (none)` /
  `1 (SubscribeToEvents)`), `WriteMask`/`UserWriteMask`, `Historizing`, `MinimumSamplingInterval`,
  `IsAbstract`/`Symmetric`/`InverseName`, `ContainsNoLoops`, `DataTypeDefinition` and the optional
  `AccessRestrictions`/`RolePermissions`/`UserRolePermissions` (shown only when the server implements them).
  Bit fields display their member names, which also improves `AccessLevel`/`UserAccessLevel`. Downloads, JSON
  and CSV exports are deliberately unchanged: the extra attributes are read for the panel only.
- **Events tab: *Use browser selection*** — takes the source NodeId from this session's address-space tree,
  next to the manual entry and the default Server object.
- **Live monitor: `DataChangeFilter` and runtime subscription controls** — the Live monitor can request a
  trigger (`Status`, `StatusValue`, `StatusValueTimestamp`) and an absolute or percent deadband. Because
  asyncua's `subscribe_data_change` cannot carry a filter, a filtered subscription creates its monitored items
  through the public `create_monitored_items` path; a filter is fixed at start. While running, **Apply
  intervals** modifies the publishing interval (`ModifySubscription`) and every item's sampling interval
  (`ModifyMonitoredItems`), and **Server mode** applies `SetMonitoringMode`
  (`Reporting`/`Sampling`/`Disabled`) to all items. Refused modes and per-item refusals are reported; a server
  may revise the intervals, and the revised publishing interval is shown.
- **Condition acknowledgement** — a condition event from a `ConditionType`/`AcknowledgeableConditionType`
  subscription now carries its condition identity (`ConditionId`/`NodeId`, falling back to `SourceNode`) and
  EventId. Selecting it enables **Acknowledge condition…**: the operator may add a comment, sees the exact
  endpoint, condition node and EventId in the confirmation built by
  `operator_text.acknowledge_condition_confirmation`, and exactly one `Acknowledge` method call is sent through
  `write_service.acknowledge_condition` with `WriteAuthority("operator-dialog", …)`. The method's
  `InputArguments` must be (ByteString, LocalizedText) or nothing is sent; `Confirm`, `Enable` and `AddComment`
  are never called, nothing is retried, and a cancelled request sends nothing.
- **Server status & diagnostics tab** — one batched Read of the standard `ServerStatus` values
  (state, current/start time, uptime, shutdown fields), the `ServerDiagnostics` summary counters and the
  `ServerCapabilities` limits this client depends on (`MaxNodesPerRead`, `MaxNodesPerBrowse`,
  `MaxMonitoredItemsPerCall`, continuation points, sessions/subscriptions, sample rate). The tab also shows this
  session's live-monitor subscription and items as the client sees them. Optional values a server returns as
  Good-but-null are shown as *not provided*; bad StatusCodes are shown with their code. Nothing is written and
  no method is called — `GetMonitoredItems` is deliberately not invoked.
- **History tab / raw `HistoryRead`** (`opcua/history_service.py`) — reads the stored values of one variable
  through `HistoryRead` with `ReadRawModifiedDetails`: an optional From/To range (open range = `ua.get_win_epoch()`
  on both ends), a value cap (default 1000, maximum 10 000) and `TimestampsToReturn.Both`. Continuation points
  are followed up to 50 pages and released (also in `finally`), every `DataValue` is decoded through the shared
  `decode_data_value()`, and results are sorted oldest-first. A Good-but-empty answer is not an error: the
  result records the node's `Historizing` attribute and says whether the node does not historize or the range
  holds no values. Nothing is written and no `HistoryUpdate` is sent.
- **Write & call page** — an interactive page for one variable write and one method call, both through
  `opcua/write_service.py` with `WriteAuthority("operator-dialog", …)`. **Read node** shows NodeClass, DataType,
  ValueRank, access level and the current value; **Write value…** parses the text with the server's
  DataType/ValueRank, shows a confirmation built by `operator_text.write_value_confirmation` (endpoint, node,
  value, type, previous value, restore choice, equipment warning), sends exactly one write, reads it back and
  compares it, and — only when ticked — performs one further verified restore write. **Read signature** lists the
  method's `InputArguments` as editable rows; **Call method…** confirms the exact object/method/arguments, checks
  `Executable`, sends exactly one call and reports the output arguments. Nothing is retried and a refused value
  never reaches the confirmation dialog. `WriteResult` reports the write and the optional restore, and
  `CallOutcome.status_code` is now `Good` on a successful call.
- **Value read options: `IndexRange` / `MaxAge` / `TimestampsToReturn`** — the Address space *Value* panel now
  reads with options: a NumericRange slice (`1:3`, `0,2:4`; validated locally so a malformed range never reaches
  the server), a `MaxAge` in milliseconds (`0` lets the server answer from a cache) and a `TimestampsToReturn`
  choice (`Source`/`Server`/`Both`/`Neither`). `OpcUaService.read_value_with_options()` and
  `opcua/value_read.py` build one `Read` request for the Value attribute and report what was asked for next to
  the decoded value; whether the server honours a slice or the timestamp choice is stated as the server's
  decision, never assumed. The demo server accepts both and returns the whole value with both timestamps, which
  the client reports instead of pretending it sliced.
- **Write & call: metadata attribute writes** — the page can now change one node's `DisplayName` or
  `Description` (**Write attribute…**): the request is previewed, confirmed with the text and the current value
  (`operator_text.attribute_write_confirmation`), sent exactly once through
  `write_service.prepare_attribute_write` → `send_prepared_attribute_write` with
  `WriteAuthority("operator-dialog", …)`, then read back and compared. Only those two attributes are writable and
  the name is matched case-insensitively; an empty text or any other attribute is refused locally. Servers usually
  allow non-Value writes for administrators only, so asyncua's demo server answers `BadUserAccessDenied` —
  reported, never retried. `OpcUaService.attribute_write_preview` / `write_attribute_value` expose the path.
- **Address-space browse filters** — a filter row above the tree browses with an explicit reference type
  (`HierarchicalReferences`, `Organizes`, `HasComponent`, `HasProperty`, `HasChild`, all references), a
  `Forward`/`Inverse`/`Both` direction, optional subtype inclusion and a `NodeClassMask`. **Apply filter** reloads
  the current root with the selection and the status line names what was asked for; a late browse result that
  belongs to a replaced tree is discarded instead of touching a deleted item. `models.BrowseOptions` +
  `browse.browse_children(..., options=...)` carry the settings; the default browse (forward hierarchical
  references with subtypes) is unchanged, and an unparsable reference-type NodeId is refused locally.
- **Node management (AddNodes / DeleteNodes)** — the **Write & call** page gains a *Node management* group: create
  one `Object` or `Variable` below a parent (BrowseName, DisplayName, namespace, and for a variable a DataType plus
  an initial value parsed with the server's typing) or delete the target node. `opcua/node_management.py` is the
  only module that sends these services; every request is previewed, confirmed with
  `operator_text.node_create_confirmation` / `node_delete_confirmation`, sent exactly once under
  `WriteAuthority("operator-dialog", …)` and verified: a created node is read back (DisplayName) and appears in the
  parent's children, a deleted node is confirmed gone by reading it. The client never invents a NodeId (a null
  identifier asks the server to assign one), deletes target references with the node, checks nothing for children
  and offers no undo. asyncua's server permits both services for `UserRole.Admin` only, so the demo server answers
  `BadUserAccessDenied`.
- **Demo server history** — `opcua-demo-server --history` historizes Temperature and Speed in the server's
  in-memory historian, so the History tab can be exercised locally and in tests.
- **Find servers (FindServers directory)** — the Connection tab gains **Find servers…**: it sends one
  `FindServers` request to a discovery endpoint (an LDS, a GDS, or any server) on a temporary
  SecurityPolicyNone channel, so no session, identity or certificate decision is involved. The dialog lists each
  `ApplicationDescription` (name, application URI, type, first discovery URL, full tooltip), supports an optional
  application-URI prefix filter, and **Use selected URL** puts the chosen discovery URL into the endpoint field.
  An application without a discovery URL is listed but cannot be adopted; a refusing or silent endpoint becomes
  an actionable connection error. Nothing is registered, nothing is retried, and no application is connected to
  automatically.

### Changed

- **Shared bounds for intervals and row caps.** `defaults.py` now owns the publishing/sampling interval bounds, the
  notification window, the latency sample cap, the traversal concurrency/batch-size clamps and the keep-row limits
  used by both the models and their spin boxes, so a normalised config and its widget always agree.
- **Model and tab plumbing split for maintainability.** `models.py` is now the `models/` package (one module
  per feature cluster, with `__init__.py` re-exporting the same public names), the session pages share
  `gui/tabs/base.py`, and the content tabs cache their connection state from `set_connected(...)` instead of
  reading `OpcUaService` from the GUI thread. No public behaviour or persisted format changed.
- **Project and log file I/O runs on the worker loop.** `AsyncRunner.submit_call()` executes a blocking callable
  on the loop's executor. *File → Save/Open project* now captures or applies widget state on the GUI thread while
  the file read/write happens off it; the log export writes in the executor too. The synchronous
  `save_project` / `load_project` methods remain for tests and callers that need a completed write.
- **Connection establishment moved out of the façade.** `opcua/session_setup.py` now owns endpoint discovery,
  FindServers, client construction, security/identity setup and namespace loading; `OpcUaService.connect()` keeps
  validation, certificate checks and the disconnect-before-open ordering, then assigns the returned state. The
  single-client construction guard now points at `session_setup.py`.
- **`client_service` delegates subscription and read state.** The live-monitor and event-subscription lifecycles
  moved to `opcua/monitor_session.py` / `opcua/event_session.py`, browse/node-detail/value reads to
  `opcua/node_reader.py`, and NodeId normalisation to `opcua/node_ids.py`; `OpcUaService` keeps every public
  method and delegates. The three certificate pass-throughs were removed; the Connection tab uses the
  `TrustStore` and `summarize_certificate()` directly. No behaviour changed.
- **Test and error-handling hardening.** `AsyncRunner` no longer keeps a cancel marker for an already-finished
  task and now guards its cross-thread bookkeeping with a lock; `SequenceBusyError`, `SequenceAborted` and
  `MetadataUnavailable` derive from `OpcUaExplorerError`; boundary tests pin the single `Client(...)`
  construction site, the single GUI asyncio bridge and the asyncua-free CLI front ends. `pytest-xdist` is
  available for `-n auto --dist loadscope`; the default run is unchanged.
- **Documentation presents the client as a full OPC UA client.** `README.md`, `PLAN.md`,
  `docs/architecture.md` and `HANDOFF.md` no longer label the application or whole features "read-only": the
  wording describes what each pane does (a `FindServers` lookup, one batched `ServerStatus` read, raw
  `HistoryRead`, a structural comparison) and which operations a default test run sends. Write, method call and
  sequence execution are described as the full features they are. No behaviour changed.
- **NodeSet2 export reports what it cannot write.** `NodeSet2Result.limitations` now names `WriteMask` /
  `UserWriteMask`, `AccessRestrictions`, `RolePermissions` / `UserRolePermissions`, `Symmetric` / `IsAbstract`
  of custom ReferenceTypes, `IsAbstract` of custom DataTypes and skipped `View` nodes, because asyncua's XML
  exporter has no writer for them. The NodeSet2 summary text, the JSON manifest and the GUI/CLI output
  therefore state the omissions instead of presenting the file as lossless.
- **CSV export keeps value provenance.** The flat inventory gains `value_encoding` (`json` / `unsupported` /
  `unavailable`) and `unavailable_attributes` (sorted `Attribute=StatusCode` pairs, matching the JSON), and
  `value_status` now carries the StatusCode of a refused or undecodable Value instead of an empty cell. Readers
  that use the header row are unaffected; the JSON and NodeSet2 formats are unchanged. The example
  `examples/demo-address-space.csv` is regenerated.
- **JSON snapshots record the complete traversal configuration.** `source.traversal` now also stores
  `max_references_per_node`, `include_description` and `follow_subtypes`, and a loaded snapshot keeps those
  bounds. Existing version-1 documents keep loading unchanged (a missing key falls back to its default), so
  `format_version` stays 1.
- **Export tab reworked around completeness.** The new *Export content* group carries both switches — variable
  values and node descriptions (new, and persisted in the project's export state) — and a new **Export coverage**
  panel states what the downloaded snapshot contains, which options were off, the limits/inaccessible/refused
  counts, the attributes that are details-panel-only, and what each output format can carry. NodeSet2's own
  omissions remain in its export summary.

- **One write path, now enforced.** The optional "restore the previous value" write in the guarded checks runs
  through `opcua/write_service.py` (`restore_value`: one write + read-back, `outcome_unknown` when the effect
  cannot be checked) instead of sending on its own. Every sending function in that module takes a keyword-only
  `authorization: WriteAuthority` without a default — `operator-dialog` plus the check id for guarded checks,
  `sequence-document` plus the step for sequences — and records it on the outcome (and in the check data /
  step result). `tests/unit/test_layer_boundaries.py` now fails if a `write_value` / `call_method` call appears
  outside `write_service.py`, or if `authorization` gains a default.

### Fixed

- **Unreadable method metadata is no longer reported as "no arguments".** `read_input_arguments()` returns an
  empty list only when the `InputArguments` property is genuinely absent (`BadNoMatch`). A failed browse/read or a
  malformed argument entry now raises `MetadataUnavailable`, which the write/call, guarded-check and sequence
  surfaces already report as a refusal instead of sending a call with a wrong argument list.
- **Write & call keeps its layout when the window shrinks.** The page now lives in a scroll area, so its five
  groups keep their natural size and the page scrolls instead of squeezing labels, buttons and line edits.
- Labelled widgets show their literal ampersand again. Qt draws tab labels and group-box titles with
  `Qt::TextShowMnemonic`, so a single `&` was consumed as a mnemonic marker and the next letter was
  underlined: the `Write & call` and `Logs & reports` tabs rendered as `Write _call` / `Logs _reports`, and
  four group-box titles (`Client certificate & private key`, `Limits & batching`, `Timing & sampling`,
  `Guarded write & method call`) lost their `&`. These texts now use `&&`, and a session tab title taken from
  a project file or a server application name is escaped the same way. `QLabel` texts are unchanged because
  labels without a buddy render `&` literally.

## [0.1.1] - 2026-11-16

### Added

- **Address-space comparison core** (`opcua_explorer/compare.py`) — compares two
  downloaded snapshots structurally. Nodes are identified by namespace URI +
  identifier, so sessions with different namespace indexes compare correctly;
  renumbered NodeIds are matched by qualified browse path when that match is
  unambiguous; values are compared only for explicitly listed nodes (status,
  variant type, payload with optional float tolerance); an ignore list covers
  volatile nodes. Cancelled or limit-hit snapshots, inaccessible nodes and
  different identities produce warnings and a separate "not comparable" bucket
  instead of a false "equal" or a false difference.
- **`opcua-compare` command** (Qt-free, read-only) — downloads the reference and
  the candidate address space with the same identity, prints the comparison
  summary and writes a versioned JSON document and/or a self-contained HTML
  report. Exit code `3` means "compared, differences found", so the command works
  as a CI gate. It reuses the connection, traversal and certificate-approval
  helpers of `opcua-export`; `--candidate-policy` / `--candidate-mode` cover
  devices that advertise different endpoints.
- **Comparison sample reports** (`examples/sample-comparison.*` and
  `examples/sample-comparison-differences.*`) with
  `scripts/generate_example_comparison.py`.
- **Shared Compare tab** — pick a reference and a candidate session, download both with one scope and review the
  differences (missing / extra / changed / not comparable) in a filterable table with a per-node attribute
  detail, then export the same JSON/HTML reports the command writes. The tab is read-only, owns no client and no
  subscription, and inherits no session state from the other tabs.
- **Saved JSON exports as a comparison side** — `exporters/json_loader.py` reads the address-space document the
  Export tab (or `opcua-export`) writes back into a snapshot, preserving node attributes, references, values,
  the connection identity and the download's `limits_hit` flags. `opcua-compare` accepts `--reference-file` /
  `--candidate-file` (two documents compare completely offline), and the Compare tab lists *Saved JSON export…*
  for either side, so a retired device remains the baseline.
- **`opcua-compare` bundle** — `packaging/opcua-compare.spec` and a launcher build the Qt-free comparison command
  as a third standalone archive (`opcua-compare-<platform>.zip`); both workflows smoke-test it, including an
  offline comparison of the committed sample.
- **Operator sequences** (`opcua-explorer-sequence`, version 1) — an ordered device workflow (acquire, change,
  read back, release) is a document, not application code: `preconditions` (usually read-only checks, with an
  optional `ensure` that may set a prerequisite), an optional operator-defined
  `gate` (`on` / `verify` / `keepalive` / `off`, always released in `finally`) and a body of `write`, `expect`,
  `assert`, `ensure`, `call`, `delay` and `wait_until` steps, with `${name}` inputs. Values are typed from the
  server (DataType, ValueRank, `InputArguments`), including enumerations, structures and arrays; targets may be
  NodeIds or browse paths resolved through `TranslateBrowsePathsToNodeIds` (complete, unambiguous matches only).
  One send per step, no retry, `outcome_unknown` for a cancelled in-flight operation, no armed state and no
  per-write dialog. Surfaced by the **Sequences** tab (document, inputs, Dry run, Run, Stop, live timeline, gate
  state and an operator-triggered release), by `opcua-run-sequence` (`--dry-run`, `--input`, `--json`, exit codes
  0/1/2) and in the project file (version 2; version 1 files still load).
- **Sequence demo suite** — `examples/README.md` indexes six runnable documents (`demo-01-write-readback`,
  `demo-02-method-calls`, `demo-03-wait-and-optional`, `demo-04-gate-from-writes`, `demo-05-failure-handling`,
  `demo-06-value-types`) with their purpose and expected exit code; the demo server gained `--no-updates` and
  writable demo variables so those runs are deterministic.

### Fixed

- **`ValueRank 0` was treated as a scalar** — OPC UA defines `0` as "one or more dimensions", and asyncua-based
  servers report it for array variables, so writes to arrays were refused ("is not a number"). Ranks `0` and `1`
  are now a one-dimensional array, `-1` is a scalar, `-2`/`-3` are decided from the entered text and matrices are
  still refused.
- **Sequence comparisons bypassed the server-driven type resolution** — `expect`, `assert` and `wait_until`
  parsed the expected text with the built-in parser only, so an enum or structure node failed with
  "DataType … is not supported for guarded test writes". They now resolve the type exactly like a write does.
- **Qt runtime pinned to `PySide6==6.11.3`** — 6.12.0 aborts the process with
  `Fatal Python error: none_dealloc: deallocating None` after a few hundred `QTreeWidgetItem` rows (Shiboken
  refcount regression). `tests/integration/test_pyside_stability.py` reproduces the churn in a subprocess; an
  upgrade must keep that test green.

## [0.1.0] - 2026-11-14

First released version. Desktop OPC UA client for browsing, downloading and
exporting an address space, with deliberate security handling, live monitoring,
functional checks and a Qt-free export command.

### Added

- **Connection & security** — endpoint URL entry, endpoint discovery, selection
  of security policy and message security mode, anonymous / username-password /
  certificate identity, client certificate and key configuration, timeouts, and
  connection diagnostics.
- **Multi-session window** — every session lives in its own tab with its own
  `OpcUaService` and client (`File → New connection`, `Ctrl+N`); closing a tab
  releases only that session. Shared tabs: **All monitors** (read-only merged
  view of every session's items and notification log, with a session filter) and
  **Logs & reports** (summaries prefixed with the session name).
- **Automatic reconnect** — "Keep reconnecting when the link drops" (on by
  default) with a Resilience toggle, transient reconnect states shown as
  "Link lost · reconnecting…", monitor resubscription and namespace re-read after
  recovery; with reconnect off the link is reported lost once and the dead
  client released.
- **Address space browser** — lazy tree from Root/Objects or any NodeId,
  attributes panel (NodeId, namespace URI, resolved DataType name, ValueRank,
  AccessLevel, …), references with direction, explicit value read, copy NodeId,
  search inside a downloaded snapshot, and session-local **●**/**○** markers for
  nodes that are running or queued in the live monitor.
- **Bounded download** — graph-correct traversal (visited set, depth and node
  budget, concurrency, batch size), namespace filter, progress, cancellation
  with continuation-point release, and a limits report.
- **Export** — JSON (`format_version` 1, canonical document with separate
  forward-reference list and always-present namespace URI table), CSV (UTF-8 with
  BOM) and NodeSet2 XML. Values are excluded by default; when enabled they are
  encoded faithfully (arrays, `DateTime`, `ByteString`, `ExtensionObject`) or
  explicitly flagged as unsupported instead of stringified.
- **NodeSet2 export** — dependency closure (parents, supertypes,
  `HasTypeDefinition`, `HasEncoding`, type members, method argument properties)
  with namespace 0 referenced and never duplicated, missing dependencies
  reported with their reason, custom DataTypes without a `DataTypeDefinition`
  excluded and reported, self-validation after writing (namespace declarations,
  `ParentNodeId` resolvability, dangling references) and optional XSD validation
  (`uv sync --extra validation` installs `lxml`).
- **Headless export CLI** (`opcua-export`, Qt-free) — the same services,
  traversal, dependency closure, writer and self-validation as the Export tab;
  `--endpoint`, `--output`, repeatable `--node`/`--namespace`, `--max-nodes`,
  `--max-depth`, `--values`, `--no-dependencies`, `--max-dependencies`,
  `--schema`, `--manifest`, security options, `--quiet`/`--verbose`. Exit codes
  `0` success / `1` connection or export failure / `2` unusable arguments /
  `3` written but structurally invalid. Passwords are accepted only via
  `--password-env` or an interactive prompt, never as an argument.
- **Live monitor** — one data-change subscription over explicitly added NodeIds
  (also via **Monitor node** in the Address space tab); per-node table with the
  latest value updated in place plus an append-only, bounded notification log;
  pause/clear, add/remove while running, configurable publishing/sampling
  intervals.
- **Functional tests** — eleven bounded checks: endpoint discovery, session
  state and authentication, namespace array, browse root/target, attribute
  reads, variable read, subscription creation, monitored-item notifications,
  bounded read latency, and an opt-in connection-loss/recovery check that runs
  last.
- **Guarded write & method call** (off by default) — one target per operation,
  consent switch plus exact-target confirmation dialog, server-side DataType and
  ValueRank validation, method argument validation against `InputArguments`,
  read-back verification, and restore of the previous value only when
  explicitly requested and itself verified.
- **Reports** — JSON and self-contained, escaped HTML with endpoint, security
  configuration, authentication mode, UTC timestamps, durations, per-check
  StatusCodes, measurements, coverage limitations and environment details
  (application, asyncua, PySide6, Python, platform).
- **Project files** — versioned JSON (`format`, `version` 1, suffix
  `.opcua-project.json`) storing every session's connection profile, start node,
  export, monitor and test settings; never passwords, key passwords, certificate
  bytes or trust decisions. Opening a project never connects, subscribes,
  downloads, writes or runs anything.
- **Demo server** (`opcua-demo-server`) — graph-shaped model with a shared child,
  a cycle, a second namespace, a custom DataType and values of type Double,
  Boolean, String, array, DateTime, ByteString and ExtensionObject; anonymous,
  username and certificate-based setups.

### Changed

- All asyncua work runs on a single asyncio loop in a worker thread; the GUI
  thread never awaits and receives plain dataclasses through queued signals.
- Version is resolved from installed distribution metadata
  (`importlib.metadata`); `pyproject.toml` remains the single source of truth
  and is covered by `tests/test_version.py`.
- Numeric defaults live once in `defaults.py`; shared name/format helpers live in
  `opcua/ua_names.py`, `formatting.py` and `check_support.py`; safety-relevant
  operator text lives in `operator_text.py`.

### Security

- No silent downgrade: the selected policy/mode pair must be advertised by the
  server, otherwise the connection fails with the list of advertised
  combinations.
- Explicit certificate approval: the server certificate is parsed locally, its
  SHA-256 fingerprint shown, and nothing connects until the operator confirms
  it out-of-band; a changed certificate triggers a new review. Approved DER is
  the only input that bypasses asyncua's implicit certificate fetch.
- Credentials are never persisted (connection profiles have no password field
  and `assert_no_secrets()` re-checks the JSON before writing); passwords and
  key passwords are cleared from the form after connecting.
- Secret redaction in logs, including `password=…` patterns, PEM private-key
  blocks and formatted exception tracebacks.
- Read-only by default: browsing, download, export, live monitoring and the
  default test suite send only `Read`, `Browse`,
  `CreateSubscription`/`CreateMonitoredItems`, `DeleteMonitoredItems` and
  `DeleteSubscriptions`. Writes and method calls are single-target,
  confirmation-gated and never repeated or restored automatically.

### Packaging

- PyInstaller one-folder bundles from `packaging/*.spec` for Linux x64 and
  Windows x64: `opcua-explorer` (GUI) and `opcua-export` (headless, no Qt),
  built by `.github/workflows/package.yml` and attached to a GitHub Release by
  `release.yml` on a `v*` tag. The demo server is deliberately not bundled.
- Bundled and `uv`-run installations share settings, trust store and project
  files because both use the same per-user locations. Windows bundles are
  unsigned.

### Tests

- 260 tests: fast network-free unit tests (serialization, certificate summaries,
  endpoint selection, trust store, redaction, JSON/CSV shape, report documents,
  NodeSet2 validation, CLI argument mapping) and integration tests against
  in-process demo servers (discovery, authentication, browsing, bounded
  traversal on a cyclic graph, exports and NodeSet2 round-trip import, guarded
  writes and method calls, secure connections, certificate rejection, the
  functional suite, `opcua-export` end to end).
- Headless GUI tests (`QT_QPA_PLATFORM=offscreen`) cover the asyncio bridge,
  window wiring and real tab workflows including connection loss and automatic
  reconnect, two independent sessions and project save/load.
- `ruff` lint gate clean.

### Known limitations

- NodeSet2 export is not a model authoring tool: it writes what the session
  could read and reports what it could not (no merge, patch or model
  versioning).
- Writes and method calls are single-target and opt-in; only namespace-0
  built-in DataTypes can be written, custom structures and enumerations are
  refused rather than encoded on a guess.
- No stress or soak testing, no network scanning; latency is a bounded sample
  of ordinary reads.
- The connection-recovery check is opt-in and disruptive (it closes the secure
  channel and reconnects); it is separate from the session-level auto-reconnect
  toggle.
- The functional suite covers one session, one browse root and one variable
  NodeId; values are point-in-time reads (no HistoryRead).
- NodeSet2 value fidelity is limited by asyncua (some method-argument fields can
  be lost on re-import); argument properties themselves are always written.
- Concurrent sessions share one window and one asyncio loop and do not compare
  or merge data; a server that limits sessions can refuse a second one, in which
  case the StatusCode is shown and nothing is retried silently.
- A project file is a configuration snapshot, not a session restore: it records the
  endpoints, the sequence document and the page each session was on, but it never
  re-opens a connection, restores a subscription or replays a write.
- Not included by policy: unrestricted stress testing, automatic
  production-network scanning, automatic writes or method invocation, automatic
  value restoration, and any OPC UA certification claim.
