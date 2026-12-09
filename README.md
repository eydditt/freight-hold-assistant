# Port Desk — Capstone 2

**Author** Nik Aidit Amyrul · SHRDC Ensuring Employability Program

Port Desk helps Selat Bestari Logistics staff explain a Port Klang shipment hold or D&D charge. Staff can find evidence by job, bill of lading or container, look up current procedures and review Telegram drafts. An authorised person approves a reply before delivery.

## What the prototype covers

- Operations staff can check import and export timelines, document discrepancies and code-calculated D&D estimates. The desk sends ambiguous cases to manual review.
- A linked simulator chat can raise a ticket. Operations staff and supervisors check the sources before approving, editing or rejecting replies. Administrators manage accounts, chat links and procedure updates.
- The read-only staff assistant looks up permitted tickets, current procedures and related historical cases. The optional local model ranks controlled freight topics. The default workflow runs locally without a hosted model.
- Production deployment, a formal transfer assessment for real Telegram traffic and a wider independently labelled evaluation are future work.

See the [architecture and privacy boundary](docs/DESIGN.md).

## Run on Windows

1. Place this project folder beside the lecturer’s `exports` and `company_files` folders, inside the extracted lecturer package. For a different layout, set `DATA_ROOT` in `.env` to the extracted lecturer folder.
2. Install Python 3.12. Open PowerShell in this repository and install the requirements.

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

3. Start Docker Desktop. In the lecturer folder, double-click `system_start.bat`. The job screens use port 8081, the Telegram simulator uses 8082 and the test mailbox uses SMTP port 1026. The application uses exports only.
4. Create one account per role. Each command asks for a password of at least 12 characters. Use staff test mailbox addresses for this exercise.

   ```powershell
   .\.venv\Scripts\python.exe -m freight.server --create-user admin admin admin@staff.example
   .\.venv\Scripts\python.exe -m freight.server --create-user reviewer operations reviewer@staff.example
   .\.venv\Scripts\python.exe -m freight.server --create-user supervisor supervisor supervisor@staff.example
   .\.venv\Scripts\python.exe -m freight.server
   ```

5. Open [the staff desk](http://127.0.0.1:8090). Initial OCR can take several minutes. Use `--no-ocr` for a quick text-only start. OCR uses installed Tesseract or Windows OCR and supports four page rotations. Install a Windows language pack with OCR support if needed.
6. In Administration, verify the chosen simulator chat against the lecturer’s contact CSV and save the verified chat ID and party code. In the simulator, send a question containing a single job, container or B/L. As reviewer, open the ticket, inspect its evidence and approve or reject it. As supervisor, inspect the history and reassignment control.
7. For a short reminder demonstration, enter `REVIEW_REMINDER_MINUTES=0.1` in `.env`, restart and send a new supported query. Allow the worker’s next 10-second reminder check. The normal threshold is 120 minutes.

Run the full unit suite and the aggregate dataset check locally.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m tools.holdout
.\.venv\Scripts\python.exe -m tools.benchmark ..
```

## Synthetic and live Telegram demos

On Windows, `START_PORT_DESK.cmd` is a shortcut for the server command. It accepts the same arguments, including `--create-user`, `--synthetic` and `--no-ocr`.

For a private, reproducible demo independent of Docker, run `python -m tools.demo_services` in another terminal and append `--synthetic` to the three account-creation commands and the app start command. The synthetic app uses its own account database. Link simulator chat `900001` to `P9001`. Ask “Why is demo shipment IM269001 held?” in the demo channels at [127.0.0.1:8082](http://127.0.0.1:8082). Choose the unlinked demo sender to verify the manual queue. Ask “The cargo was undervalued” in the staff assistant. Synthetic job `EX269002` demonstrates insufficient evidence.

For the lecturer’s separate real Telegram demonstration, create your own bot in [BotFather](https://t.me/BotFather). Keep the token in the private `.env`, set `TELEGRAM_BASE=https://api.telegram.org`, and run the app with `--synthetic`. Send a text to the bot from a private test account. Obtain that chat ID from the account’s own Bot API update locally, verify it with the account owner and link it to `P9001`. Send a fresh synthetic job question and approve it from the staff desk. Keep the token and chat ID out of recordings and Git history. Restore the loopback base for the lecturer dataset. App startup enforces synthetic mode for the public Telegram endpoint.

## Demo video

The 42-second recording follows a synthetic shipment from the first customer message to the reviewed reply. It also shows the overdue email, staff assistant and manual review for an unlinked sender.

[Download the captioned Port Desk demo](https://github.com/eydditt/freight-hold-assistant/blob/main/docs/Capstone2_Demo.mp4?raw=true)

## Documents

- [Design and architecture](docs/DESIGN.md)
- [Privacy Design Note and DPIA](docs/PRIVACY.md)
- [Security, load and harness](docs/OPERATIONS.md)
- [Evaluation, cost and time saved](docs/EVALUATION.md)
- [Masked run log](docs/MASKED_RUN.md)

## Assumptions and known limits

- Scenario clock is 20 November 2026. Shipment links use known IDs and unique matches. Duplicate job keys block automated customer delivery. An absent hold reason or close competing causes go to manual review.
- D&D is an estimate based on calendar dates and inclusive counting, as the training tariff starts on the movement date. The estimate may differ from posted charge rows. Per-container attribution needs dated evidence. Review carrier overrides, overlap and rolled-box loading dates manually.
- The default retrieval engine uses a bilingual freight vocabulary and controlled topic mapping. The optional local model reranks already-recognised topics. Broad queries outside this vocabulary and partial OCR can miss useful sources.
- Source documents shown to authorised staff can include personal data. Keep the source package private. SaaS deployment, encrypted backup management, shared secret storage and production identity verification are outside this classroom deployment.

## Improvement plan

1. **Operations and brokerage, first week.** Agree on a short reason code and a timestamp for each status transition, including who is waiting for whom. Use job and event IDs in outbound subjects. Test on ten imports and ten exports and review labels with a supervisor. The effort is mostly coordination, and the risk is low adoption if staff have to log the same event twice.
2. **Finance and carriers, next two weeks.** Capture each free-time override, box-level invoice line and release milestone in structured fields. Reconcile totals against invoices before surfacing claims or probable responsibility to customers. This needs export changes and finance validation.
3. **Engineering and privacy owner, later.** Add a locally evaluated multilingual embedding model for ambiguous staff questions, more scanner-quality benchmarks, and a second reviewer for disputed charges. Measure import and export accuracy on an independently labelled set before relaxing manual handover. Plan for encrypted backups and an approved identity workflow before serving real customers.

The review timing exercise and deployment limitations are described in the [evaluation](docs/EVALUATION.md).

## AI assistance

ChatGPT and Codex assisted with prototype development, validation, documentation and the synthetic demo. The staff reviewer is responsible for verifying the evidence and approving customer wording.

## Licence

The project source uses the [MIT licence](LICENSE).
