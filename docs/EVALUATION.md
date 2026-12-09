# Evaluation, cost and time saved

## Results

| Check | Result | What it measures |
| --- | --- | --- |
| Automated workflow and business rules | 8 of 8 tests passed | Approval edits, once-only update and send, role and ownership checks, repeat reminder protection, cause citation, deterministic charge tiers, comparable document fields and privacy markers |
| Lecturer data integration | 100 shipments, 673 PDF files, 16 current procedures | Read-only integration across the supplied sources |
| OCR exercise | 212 of 221 attempted scan pages produced text. 241 document pages linked in the OCR run. | Extraction coverage. Text presence alone gives no assurance that all required fields were correct. |
| Final text-only extraction | 203 linked document pages | Includes linked invoices recovered through packing-list invoice references |
| Staff procedure queries | Concept retrieval 9/10, plain keyword retrieval 6/10 | Presence of the expected current document on ten authored questions. The same author selected the retrieval topics and wrote these questions. |
| Citation bounds | 10/10 queries for each retrieval approach | Document section and page references are within the parsed file; empty results count as no invalid citation. |
| Concurrent lookups | 800 lookups in 0.189 seconds on 8 workers | In-memory search and calculation, excluding browser, OCR and SMTP |
| Supported cause coverage | 59 of 100 shipments | Fraction with a primary supported cause. There is no gold-standard label for all 100 shipments in this report. |
| Synthetic browser verification | Passed | Admin denial, simulator intake, evidence and PDF links, overdue SMTP reminder, explicit approval, single reply and handover for an unlinked sender |

### Separate synthetic holdout

Run `python -m tools.holdout` after installing the requirements. Eight scenarios were authored after the application was frozen for publication. Their expected outcomes were written before execution. The cases cover imports, exports, low-confidence evidence, overlapping explanations, an instruction embedded in a notice, a cross-customer enquiry and a detention-only enquiry. These are synthetic checks of the decision path. They bypass the lecturer's document ingestion and do not estimate field accuracy.

| Holdout measure | Result |
| --- | ---: |
| Expected cause or explicit abstention | 8/8 |
| Expected evidence locator for supported causes | 4/4 |
| Draft versus manual review | 8/8 |
| Unsupported customer drafts | 0/8 |
| Expected D&D days and amount | 1/1 |
| Expected gross-weight mismatch | 1/1 |
| Canary absent from stored results and cross-customer exposure blocked | 8/8 |

The first run compared the document field against the label `weight` and reported a failure. The application returned the correct gross-weight discrepancy under its actual field name, `gross kg`. Correcting the evaluator label passed the check without changing the application or its expected business outcome. The separate rotated-image check read the invented invoice and suppressed the synthetic ID-card image. Wider independent labels, field-level OCR accuracy, and actual Telegram delivery remain outside these measurements.

### Error analysis

Routine pre-alerts originally produced false haulier signals. The ingest now ignores pre-alerts as cause evidence and requires indicators of a pickup failure. Links that resolve to multiple jobs or unknown identifiers hand over to a reviewer. Invoice-to-job matching now uses the invoice number shared with a known packing list. The comparison suppresses punctuation-only name differences, small kg rounding differences and unlabelled quantity-unit comparisons.

One of the ten authored procedure questions still missed its expected document. Some ordinary paraphrases fall outside the point vocabulary. OCR still has nine attempted pages with no usable result and the link step leaves unidentified pages out. A separate assessment should sample lower-quality pages by document type and manually check values, timestamps and custody transitions.

The remaining independent tests are the lecturer's unseen examples, the lecturer Docker simulator and actual Telegram with a user-owned bot. For grading, describe these as demonstrations to perform and avoid presenting the proxy tests as those environments.

## Cost estimate

The standard path sends **0 input tokens, 0 output tokens and 0 embedding tokens**. It costs **USD 0.00 in hosted inference** per question, per customer message and per day at an assumed 100 questions and 80 messages. The rate follows from using local code and local OCR without a hosted model. There is no inference vendor bill under this configuration.

Optional Ollama changes local compute use. Its token counts depend on the installed model and were not measured in this run. The initial OCR run took about three minutes. At an illustrative incremental 50 W for three minutes, indexing consumes about 0.0025 kWh. Local hardware, electricity and staff time still matter. Build the source snapshot once, reuse local results, keep the model optional and minimise attachments.

## Time saved

For a typical single-box hold query, assume a trained operations reviewer, known job reference, mutually consistent evidence and a routine approval. Manual baseline values are estimates. The automated lookup benchmark averages roughly 0.24 ms per call under concurrency. The synthetic browser exercise took 12.746 seconds from message submission to approval, including time for its accelerated reminder. Staff review steps below are planning estimates in minutes, including time to inspect evidence and wording.

| Step | Before, minutes | With prototype, minutes |
| --- | ---: | ---: |
| Find shipment and references | 2.0 | 0.5 |
| Locate evidence and cross-check relevant procedure | 6.0 | 1.5 |
| Reconstruct the cause and draft wording | 4.0 | 0.5 |
| Review and send response | 2.0 | 1.5 |
| **Total** | **14.0** | **4.0** |

Estimated saving is **10 minutes per eligible question, about 71%**. Incomplete records, OCR-only support or an invoice dispute can still require a full manual investigation. The table does not claim a production time study.
