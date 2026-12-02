# Passing a security review with a desktop work-capture agent

An app that watches how people work gets the hardest review an IT team runs. It sees screens, windows and keystrokes. It
runs on every laptop, and it sends data to a vendor. These are the questions such reviews ask, from security teams, works
councils and data-protection officers. For each one: what this project does, and what a production agent needs.

| # | Question a reviewer asks | What month-ledger does | What a production agent needs |
|---|---|---|---|
| 1 | What exactly is captured? | Agent prompts, browser host, path and title, git commits, file save times. No screenshots, no keystrokes. | A published capture manifest per OS, versioned, with an admin toggle for each source. |
| 2 | What leaves the device? | Nothing raw. Only redacted events and derived tables with no free text. | The same split, enforced in code, plus an on-device view where an employee can see exactly what was sent. |
| 3 | How is personal activity kept out? | Personal sites keep only a category ("banking"). Profile pages lose their titles. | Admin and employee allow/deny lists, pause on demand, and no capture in private browser windows. |
| 4 | How are secrets and PII masked, and how well? | Pattern and entropy masks, tested on 4,500 planted values in real text (93.3% recall). Every miss is listed. | The same test in CI on every release, plus a small on-device model for what patterns cannot see (unlabelled passwords, names). |
| 5 | Can it capture a password field? | Not applicable: no keystrokes. | Never read secure input fields (macOS secure input, Windows password boxes). Test it. |
| 6 | Who can see one person's data? | One person, one machine. | Aggregate by team by default, a minimum group size, no per-person ranking. Works councils ask for this first. |
| 7 | Is it legal in Germany, France and the Netherlands? | Not deployed there. | A works-council agreement template, a DPIA template, and a lawful basis other than consent (consent is weak in employment). |
| 8 | Is this "high-risk AI" under the EU AI Act? | Not deployed in the EU. | If it evaluates workers, assume yes. Keep the documentation, human oversight and logging that requires. |
| 9 | Where is data stored, and for how long? | Locally, in a gitignored folder. | Data residency options (US/EU), stated retention, deletion on request, and deletion when the contract ends. |
| 10 | Is data encrypted? | Local disk only. | TLS 1.2+ in transit, encryption at rest, per-tenant keys for enterprise, customer-managed keys as an option. |
| 11 | Can one customer see another's data? | Single user. | Tenant isolation enforced in the database (row-level security), plus a test that tries to cross tenants on every deploy. |
| 12 | What can an AI agent with access read? | The MCP server reads only derived tables. A prompt injection cannot reach text that is not there. | The same rule: agent tools read aggregates. A raw-event tool needs a separate scope and an audit log. |
| 13 | What can an agent change? | Nothing: every tool is read-only. | Writes go through a proposal a named person approves. |
| 14 | Is the binary trustworthy? | Python scripts, readable. | Signed and notarised builds (Apple, Authenticode), an SBOM and provenance per release, no self-updating code outside the signed channel. |
| 15 | How does IT roll it out and remove it? | Not packaged. | MDM packages (Intune, Jamf), silent install, central config, a kill switch, clean uninstall. |
| 16 | Does it slow laptops down? | Batch scripts, minutes per month. | CPU, memory and battery budgets per OS, measured on low-end hardware and shown to the buyer. |
| 17 | Does it work on Citrix or VDI? | No. | An agent inside the VDI image. Outside it you only see a "Citrix" window title, which is useless. |
| 18 | Which model providers see the data, and do they train on it? | No model call in the pipeline yet. | Named subprocessors, zero-retention or no-training terms, redaction before any model call, region pinning. |
| 19 | How do we know the numbers are right? | Classifier checked against hand labels. Before/after compares each target over the same 7 days, with caveats. | Accuracy reported per customer, before/after with a matched comparison group, and the method visible to the buyer's analyst. |
| 20 | What happens when something goes wrong? | The two AWS secrets that got through were caught by testing, fixed, and the test was kept. | An incident process with customer notice times, a security contact, and a SOC 2 Type II report the buyer can read. |

Questions 2, 4, 6 and 18 are the ones worth answering before anyone asks.
