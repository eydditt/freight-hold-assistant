# Masked run log

- Ingested 100 shipment records and 673 PDFs from approved file sources.
- Analysed 221 local scanned pages. OCR returned text on 212 pages.
- Retrieved 9/10 expected current procedures using concept retrieval and 6/10 by plain keywords.
- Ran 800 parallel in-memory lookups in 0.189 seconds.
- Passed 8 automated workflow, access, privacy and domain tests.
- Browser exercise on synthetic data verified admin access denial, a draft awaiting approval, a page-linked procedure PDF, one reminder in the test mailbox, one approved customer reply, and a manual ticket for an unlinked sender. Message submission to approval took 12.746 seconds with the accelerated reminder setting.
- Draft harness version: freight-draft-v1. Live model calls: 0.
- Logs contain aggregate results only. The demo uses synthetic shipment IDs and local test staff identities.
