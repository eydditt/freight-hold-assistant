# Design

A customer supplies a job, B/L or box reference. A sales or operations user can also look up a shipment inside the staff desk. The operations executive reviews assigned tickets and checks source evidence. The supervisor sees and reassigns all tickets and can approve replies. The admin verifies chat links, provisions accounts and reloads procedures.

```mermaid
flowchart TD
    subgraph Local["Local workstation"]
        A["Private files"] --> B["Parser and local OCR"]
        B --> D["Evidence and masking"]
        F["Identity check and queue"] --> D
        D --> M["Optional local model: topic codes only"]
        D --> H["Read-only staff assistant"]
        M --> H
        D --> G["Staff evidence review"]
        G --> I["Approved outbox"]
    end
    E["Telegram intake"] --> F
    I --> J["Telegram reply"]
    F --> K["Overdue email"]
```

| Responsibility | Implementation |
| --- | --- |
| Line parsing and linking | Legacy job regex, normalised box and B/L aliases, collision checks, XLSX header detection, MIME parsing, PDF page links and invoice reference joins |
| Cause selection | Stable event categories, dated clearance, corroboration, ambiguity threshold and evidence locator |
| Business rules | Calendar counts, carrier tariff tiers, Decimal allocation and posted invoice reconciliation for reviewers |
| Procedure assistance | Bilingual concept matching, current register, numbered evidence excerpts, optional constrained local model ranking |
| History | Similar closed-case cause category and a citation to the historical record |
| Decisions | Reviewer verifies cause and wording. Supervisor handles ambiguous cases, escalation and reassignment. Admin verifies customer ownership through a separate trusted channel |

An email or tracker remark is evidence of what its author recorded. Routine questions, pre-alerts and generic notices cannot establish a shipment cause on their own. A forecast is distinct from a paid invoice entry. Shipment answers draw no evidence from closed cases. The app stores approvals, reminders and Telegram cursors in SQLite within the local runtime folder. The original system and files stay read-only during normal operation.
