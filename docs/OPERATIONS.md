# Security, load and AI harness

## Access and delivery

The loopback staff web server authenticates with an scrypt password hash. Sessions are opaque, hashed in SQLite, eight hours long and sent in an HttpOnly SameSite cookie. State-changing forms check CSRF and localhost origins. The admin cannot read the operational queue or approve an API action. Operations staff see assigned tickets. Supervisors see all tickets and their approval audit. Private source links enforce reviewer sign-in and constrain filenames to the configured source directories.

Ticket intake and the persisted Telegram offset commit together. A repeated update is ignored. Approval records the approver, time and wording, then creates a durable pending send in the same database record. Dispatch rechecks the linked party under the same SQLite write lock used for ownership edits. A network timeout or crash after claiming the send becomes a reconciliation case. Staff verify the simulator or Telegram chat before retrying manually. This handles ambiguous transport results without claiming end-to-end exactly-once delivery.

## Capacity and failure handling

The app builds a local snapshot once and shares it across HTTP requests. A single poller reads up to 30 updates at a time and a high-frequency sender goes to manual review. HTTP and SMTP calls have timeouts. A rejected connection can be retried on the next reminder cycle. Send failures with uncertain delivery and reminder failures with uncertain SMTP acceptance require review. The app has a localhost login throttle. Single-process SQLite is intended for a small team, with the write lock deliberately held during the final send to prevent relinking races.

Staff can continue searching the snapshot while Telegram is unavailable. With OCR unavailable the app uses text PDFs. With the optional local model disabled or unavailable the app uses concept retrieval. Keep the legacy data beside the application without mounting or connecting to its database.

## Harness and prompt

The built-in assistant uses typed shipment IDs, allowlisted cause identifiers, current procedure records and source locators. It declines ambiguous causes and draft handover requires a supported cause or charge calculation. A customer instruction remains data and cannot acquire authorisation. External documents are processed for known fields or controlled evidence categories. They cannot invoke tools or change workflow state.

Set `LOCAL_OLLAMA_MODEL` to an installed local model to optionally rank a multi-topic staff procedure query. The prompt is in `freight/harness.py`. The only input allowed is a list of fixed taxonomy identifiers. The adapter validates that the result is a permutation of those identifiers, bounds output and falls back on malformed, slow or unavailable results. Draft content uses evidence-backed templates with a durable `freight-draft-v1` audit marker. Model results cannot approve, send, change a shipment cause or construct citations.

## Local operation

Use SQLite copies only when the app is stopped and keep backup access equivalent to the runtime directory. Exercise deletion in a test copy before scheduling it. On live use, add scoped HTTPS hosting, MFA, per-user throttles, encryption and explicit retry reconciliation before opening the application to other machines.