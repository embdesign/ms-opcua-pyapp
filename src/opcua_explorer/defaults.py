"""Numeric defaults shared by the model, project files and the GUI.

These values used to be repeated in ``models.py``, ``project.py``, ``nodeset2.py``
and several tabs. One definition keeps a saved project, a freshly opened tab and
a normalised config in agreement.

This module is Qt-free and asyncua-free.
"""

from __future__ import annotations

DEFAULT_MAX_NODES = 20_000
DEFAULT_MAX_DEPENDENCIES = 2_000
DEFAULT_MONITOR_KEEP_ROWS = 2_000
DEFAULT_EVENT_KEEP_ROWS = 2_000

#: Default and hard upper bound for one raw-history read.
DEFAULT_HISTORY_MAX_VALUES = 1_000
MAX_HISTORY_MAX_VALUES = 10_000

#: Values one ``HistoryUpdate`` request may carry. One request, one node, no batch
#: over nodes; the bound keeps a typed list from becoming an unbounded upload.
DEFAULT_HISTORY_UPDATE_ENTRIES = 100
MAX_HISTORY_UPDATE_ENTRIES = 1_000

DEFAULT_PUBLISHING_INTERVAL_MS = 500.0
DEFAULT_SAMPLING_INTERVAL_MS = 250.0
#: Event subscriptions publish whole event fields, so a slower default than a
#: data-change subscription is deliberate.
DEFAULT_EVENT_PUBLISHING_INTERVAL_MS = 1_000.0
DEFAULT_NOTIFICATION_WAIT_SECONDS = 5.0
DEFAULT_LATENCY_SAMPLES = 10

DEFAULT_CONCURRENCY = 4
DEFAULT_BATCH_SIZE = 50
#: Hard clamps used by ``TraversalConfig`` and the Export tab.
MAX_TRAVERSAL_CONCURRENCY = 32
MAX_TRAVERSAL_BATCH_SIZE = 500

#: Interval bounds shared by MonitorConfig / EventConfig / TestConfig and their tabs.
MIN_PUBLISHING_INTERVAL_MS = 50.0
MAX_PUBLISHING_INTERVAL_MS = 60_000.0
MIN_EVENT_PUBLISHING_INTERVAL_MS = 100.0
MIN_NOTIFICATION_WAIT_SECONDS = 0.5
MAX_NOTIFICATION_WAIT_SECONDS = 120.0
MAX_LATENCY_SAMPLES = 200

#: Bounds of the "keep rows" controls in the monitor, events and unified-monitor tabs.
MIN_KEEP_ROWS = 100
MAX_KEEP_ROWS = 50_000

#: Numeric points the Live monitor's trend keeps per node. The chart follows the
#: "keep rows" bound but never repaints more than this many points, so a fast
#: variable cannot turn one refresh into a 50 000-point redraw.
MAX_LIVE_TREND_POINTS = 5_000

#: MaxAge of an explicit Value read in milliseconds. ``0`` lets the server answer
#: from a cache; the protocol maximum (uint32) means "come from the device".
DEFAULT_READ_MAX_AGE_MS = 0
MAX_READ_MAX_AGE_MS = 4_294_967_295

#: Client-certificate creation (Connection tab *Create certificate…*,
#: ``opcua-certificate``). The key sizes the generator offers and the validity
#: range it accepts; a certificate this client issues for itself is a local
#: convenience, not a PKI decision.
CERTIFICATE_KEY_SIZES = (2048, 3072, 4096)
MIN_CERTIFICATE_KEY_SIZE = CERTIFICATE_KEY_SIZES[0]
MAX_CERTIFICATE_KEY_SIZE = CERTIFICATE_KEY_SIZES[-1]
DEFAULT_CERTIFICATE_VALIDITY_DAYS = 365
MAX_CERTIFICATE_VALIDITY_DAYS = 3650

#: Rows kept per difference bucket by the address-space comparison; the counts
#: stay complete, only the listed rows stop.
DEFAULT_MAX_COMPARISON_DIFFERENCES = 2_000

#: Wall-clock limit for one side of a comparison download. ``0`` means "no limit":
#: a side that did not finish is discarded and never compared, so an unlimited
#: download is the honest default and the operator sets a budget deliberately.
DEFAULT_COMPARE_DOWNLOAD_TIMEOUT = 0.0
MAX_COMPARE_DOWNLOAD_TIMEOUT = 3_600.0

#: Device-file transfer (OPC UA Part 20 ``FileType``). A transfer is a sequence of
#: method calls, so both the chunk size and the total are bounded before the first
#: call: a device must not be able to turn one click into an unbounded download,
#: and an upload must never stream an arbitrary local file.
DEFAULT_FILE_CHUNK_BYTES = 8_192
MAX_FILE_CHUNK_BYTES = 65_536
DEFAULT_FILE_TRANSFER_BYTES = 1_048_576
MAX_FILE_TRANSFER_BYTES = 4_194_304
#: Bytes read back after an upload as evidence; the file itself is not re-read.
MAX_FILE_READ_BACK_BYTES = 4_096
