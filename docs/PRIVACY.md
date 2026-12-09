# Privacy Design Note and DPIA

## Data map and controls

| Source | Exposure | Control |
| --- | --- | --- |
| Job and party exports | Contact names, business and individual identifiers, addresses and account references | Load only fields needed for linkage and use party codes for ownership. Keep raw files private. |
| Tracker | Staff names, customer contacts and free-text remarks | Read the remarks column for controlled evidence categories. No raw remarks in the retrieval index. |
| Emails | Headers, signatures, phone numbers, addresses and untrusted content | Parse local plain-text MIME and discard attachments. Recognise evidence labels and retain restricted source locators. |
| Text and scanned documents | Names, signatures, ID copies, addresses, bank details and handwriting | Local text extraction or OCR. Image bytes are never passed to any model. Use bounded page processing, discard ID-classified pages and keep only the document fields used for comparison. |
| Procedures and closed cases | Staff/case metadata, personal references, examples and potentially unsafe historic practice | Current registered procedure sections are filtered for private fields. Historical text is indexed as controlled cause categories. Review raw history only through restricted links. |
| Telegram and tickets | Chat IDs and free-text messages | Privately verified party link, normalise references and classify intent, discard raw intake text, exclude unmatched jobs, omit chat IDs from staff views and reminder emails. |

A local authorised reviewer can open original documents and emails to recover identity context. The app compares consignee strings in local memory and labels the two displayed values “Restricted.” Neither the source documents nor the mapping of identities are model input. The optional local Ollama endpoint receives only fixed taxonomy identifiers. It receives zero images, signatures, original names, email addresses, phone numbers, identity numbers, ticket IDs or chat IDs. The prompt and audit trace record a version and bounded decision events.

The leak test inserts a fictitious name, identity number and email in customer text and checks persisted ticket data. Additional tests verify email content, cross-owner denial and the credential-free synthetic recording. These are scoped regression checks. Handwritten OCR and previously unseen personal names in a newly edited procedure still need review before release.

## Transfer and notice

The default system uses loopback Telegram, local SMTP and local processing. It does not send dataset material to a hosted model. Live Telegram is an overseas service. The live mode is synthetic-only and restricts permitted outbound wording. Telegram still receives the sender’s account metadata, their message and the approved reply. Use an account intended for testing and never include real shipment or personal details. In a real rollout the controller must document the section 129 basis, destination and recipient safeguards, onward transfers, retention, rights and alternatives before enabling overseas transfer. No production transfer basis has been approved for this prototype.

## DPIA

| Risk | Likelihood × impact before safeguards | Safeguard and residual decision |
| --- | --- | --- |
| Wrong recipient receives shipment details | Medium × high | Independent identity check, exact ownership, recheck before sending, approval and audit. Manual reconciliation when the link changes. |
| Raw export leaks into an AI service | Medium × high | Fixed enum payload, local OCR and local model only. Keep source and runtime outside publishing. |
| Procedure or historical document exposes a name | Medium × high | Category projection, registered current procedure, private source links and human inspection. Require privacy owner approval of changes in production. |
| Conversation gives a false cause or liability | High × high | Verify sources, block ambiguous cases, distinguish estimates and posted finance rows, require approval. |
| Access to staff workstation or backups | Medium × high | Windows user separation and disk encryption recommended. Keep prototype loopback-only. No production shared deployment until TLS and encrypted backups are in place. |

The company is the proposed controller and should assign an operations owner for replies and a privacy owner for access review, deletion and incidents. Keep closed tickets and associated audit entries for up to 90 days for the exercise, subject to any documented hold. Preview the purge with `python -m tools.retention` and run `--apply` after stopping the app. Remove associated backups under the same retention decision. Raw exports follow the company source retention policy. Unlink access promptly after customer contact changes.

If exposure is suspected, stop delivery, revoke access, rotate exposed credentials, record its discovery time and contain the affected system. Preserve restricted evidence, assess scope and harm, and notify the controller immediately. The controller applies the Commissioner’s breach guidance and applicable deadlines for regulator and affected-person notification, records its decision, then corrects and retests the controls.

## References checked

Official sources reviewed on 9 December 2026.

- [Personal Data Protection Act 2010, Act 709, 2026 reprint](https://pdp.gov.my/wp-content/uploads/2026/10/Akta-709-cetakan-semula-2026-BI.pdf#page=89)
- [Personal Data Protection (Amendment) Act 2024](https://www.pdp.gov.my/en/akta/personal-data-protection-amendment-act-2024/)
- [Commissioner’s cross-border transfer guidance](https://www.pdp.gov.my/en/akta/personal-data-protection-guidelines-on-cross-border-transfer-of-personal-data-cbpdt/)
- [Commissioner’s DPIA guidance](https://www.pdp.gov.my/en/akta/data-protection-impact-assessment-guideline-dpia/)
- [Commissioner’s data breach notification guidance](https://www.pdp.gov.my/en/akta/personal-data-protection-guidelines-on-data-breach-notification-dbn/)
