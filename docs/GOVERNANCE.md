# Governance template: testing Claude with fieldcheck

A template to hand to your ethics committee, IT or privacy office, or procurement team before you send research records to Anthropic's API with fieldcheck. Sections 1 to 6 describe what fieldcheck and Anthropic do, and section 7 is for your project's own details. Section 8 has the rules that usually matter in Asia-Pacific countries, and section 9 has procurement notes.

> **This is not legal advice.** It sets out facts you can check, with links, and the questions your own office should answer. Statements about Anthropic were checked against its published documents on **2026-12-01**. Statements about the law were checked against the official sources linked beside them, on the dates shown. Terms, laws and products change: check the links again before you rely on them.

**How to use it.** Copy this file. Before anything is sent, run `fieldcheck governance config.yaml --out run-facts.md` on the run you plan: it describes what that run will send and where, without sending anything. Paste the result into section 7. After the run, do the same with the run folder (`fieldcheck governance RUN_FOLDER`) to record what was actually sent and how to delete it. Fill in the rest of section 7, delete anything that doesn't apply, and send it with your ethics or data management plan.

## 1. The short version

- fieldcheck sends the **text** of each record (for example a title and abstract), with the instructions and your criteria, to Anthropic's API. Record ids, your team's labels and every other column stay on your computer.
- Under Anthropic's Commercial Terms, **Anthropic may not train models on what you send.**
- By default fieldcheck uses **Message Batches**, which Anthropic keeps for **up to 29 days** unless you delete them. Batches are not covered by a zero data retention agreement.
- Processing can be limited to the **US**. There is no Australian, New Zealand or other Asia-Pacific-only option on Anthropic's own API today. Anthropic stores data at rest in the US.
- fieldcheck is a **test**, not a live screening tool. It never makes decisions on live research data.

## 2. What fieldcheck sends and what it never sends

**Sent to the API** (by default `https://api.anthropic.com`):

| What | When |
|---|---|
| The `text` column of each record in the run, under an anonymous request number | Once per record, during the run |
| The instructions and your criteria (only the `## Criteria given to the screener` section of `criteria.md`, if it has one) | With every record, as a cached system prompt |
| The fixed answer format (decision, confidence, criteria failed, reason). It holds no record data. | With every record |
| The prompt and the text of 20 records, for Anthropic's free token counter | Once, before the run, after fieldcheck asks you. This is how it estimates the cost. |

**Never sent:** record ids; your team's labels (`label`, `label_rater2`, `label_fulltext`); any other column; file names and folder paths; the results, predictions and report.

**Kept on your computer:** everything in the run folder, including Claude's raw answers, which can quote the records. The HTML report contains record text and your labels. Treat these files like the data itself. `fieldcheck report --redact` and `fieldcheck export` make copies without the record text, for sharing.

Every run records what it sent in `summary.json`, and the report has a "What left your machine" section. `fieldcheck governance RUN_FOLDER` prints the same facts for section 7.

**The first question for your office: is any of it personal information?** Titles and abstracts of published papers usually aren't, beyond authors' names. Open-text survey answers, interview notes or case records often are, even with names removed. Most of the legal rules in section 8 apply only to personal information. If your records hold health or other sensitive information, say so in section 7.

## 3. What Anthropic keeps, and for how long

fieldcheck calls Anthropic's API under your organisation's account, so your organisation's agreement with Anthropic governs the data. For an organisation that signs up through the Claude Console, that is the [Commercial Terms of Service](https://www.anthropic.com/legal/commercial-terms) (effective 17 June 2025) and the [Data Processing Addendum](https://www.anthropic.com/legal/data-processing-addendum) (effective 24 February 2025).

**Training.** The Commercial Terms say: "Anthropic may not train models on Customer Content from Services." Anthropic's privacy centre says it [won't use inputs or outputs from commercial products for training](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training) unless you explicitly report feedback or choose to allow it. fieldcheck sends no feedback.

**Roles.** The DPA "is incorporated into and forms part of the Anthropic Commercial Terms of Service". Anthropic's privacy centre describes the customer as the [controller and Anthropic as the processor](https://privacy.claude.com/en/articles/9267385-does-anthropic-act-as-a-data-processor-or-controller).

**How long Anthropic keeps what you send:**

| What | How long | Source |
|---|---|---|
| Ordinary API requests (fieldcheck's `mode: sync`) and token counts | Anthropic's privacy centre says it automatically deletes API inputs and outputs from its back end within 30 days, with the exceptions below. Its API documentation says conversation content is not kept by default unless a feature needs storage. Ask Anthropic which applies to you if the difference matters. | [Privacy centre](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organization-s-data); [API and data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention) |
| **Message Batches** (fieldcheck's default) | Requests and results are stored for up to 29 days after the batch is created. You can delete a batch sooner (section 6). | [Batch processing: data retention](https://platform.claude.com/docs/en/build-with-claude/batch-processing#data-retention) |
| Requests flagged by Anthropic's automated safety systems | Inputs and outputs up to 2 years, even under zero data retention | [API and data retention](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention#retention-regardless-of-arrangement) |
| Data Anthropic must keep by law | As the law requires | Same page |
| Everything, when your agreement ends | Under the DPA, Anthropic deletes customer data within 30 days of the agreement ending, with exceptions for legal retention and harmful use | [DPA](https://www.anthropic.com/legal/data-processing-addendum), section H |

**Zero data retention (ZDR).** Anthropic offers ZDR by arrangement: you ask its sales team, and it is turned on for each organisation separately. Under ZDR, Anthropic doesn't store prompts or responses after the response is returned. These points matter for fieldcheck ([source](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)):

- **Message Batches are not covered.** With ZDR, run fieldcheck with `mode: sync` (direct calls). That costs about twice as much.
- Ordinary Messages requests, token counting, prompt caching and data residency are covered. Structured outputs are covered with one qualification: the answer format is cached for up to 24 hours. fieldcheck's answer format holds no record data.
- Some models (the Claude Fable and Mythos families) need 30-day retention and aren't available under ZDR. fieldcheck doesn't use them.
- With Sonnet or Opus in `mode: sync`, fieldcheck turns on Anthropic's server-side fallback, which lets another model answer a request the first declines. The eligibility table doesn't list this beta feature. Under ZDR, ask Anthropic whether it is covered, or test with Haiku, which doesn't use it.

**Deletion on request.** Anthropic's privacy centre says: "For paid API customers, we do not support ad hoc deletion" ([source](https://privacy.claude.com/en/articles/7996875-can-you-delete-data-that-i-sent-via-api)). Batches are the exception: you can delete those yourself.

## 4. Where it is processed

Two settings control location ([data residency](https://platform.claude.com/docs/en/manage-claude/data-residency)):

| Setting | Options today | What it controls |
|---|---|---|
| **Inference geo** (`inference_geo` in fieldcheck's config) | `global` (the default) or `us` | Where the model runs. With `global`, Anthropic says it may route traffic to [select countries in the US, Europe, Asia and Australia](https://privacy.claude.com/en/articles/7996890-where-are-your-servers-located-do-you-host-your-models-on-eu-servers). With `us`, only US-based infrastructure, at 1.1 times the price. |
| **Workspace geo** | `us` only | Where data is stored at rest, such as batch results. Set when a workspace is created and can't be changed. |

- fieldcheck sends `inference_geo` only if you set it in `config.yaml`. Otherwise your workspace's default applies, and the report says so.
- An admin can set a workspace's default and allowed geos in the Claude Console. A request for a geo the workspace doesn't allow is refused.
- There is no option to keep processing in Australia, New Zealand or another Asia-Pacific country on Anthropic's own API. Cloud platforms such as Amazon Bedrock and Google Cloud have their own regions and terms, but fieldcheck doesn't support them yet.

## 5. Who can see the data

**On your side:**

- anyone who can open the run folder, the report or the predictions
- anyone with an API key for the same Anthropic workspace, who can [list the workspace's batches and download their results](https://platform.claude.com/docs/en/build-with-claude/batch-processing) until they are deleted or expire. Use a separate workspace for each project (section 9).

**At Anthropic:**

- Anthropic processes the data as your processor, under the DPA, using the [subprocessors it lists](https://www.anthropic.com/subprocessors). Under the DPA, Anthropic tells you about a new subprocessor and you have 15 days to object.
- Anthropic's privacy centre says internal processes such as safety review, product support and incident response may run in countries where Anthropic or its affiliates operate.
- Requests flagged by its automated safety systems may be kept and reviewed (section 3).
- Anthropic publishes a [policy on government requests for user information](https://privacy.claude.com/en/articles/9519291-what-is-anthropic-s-policy-for-handling-governmental-requests-for-user-information).

**Question for Anthropic, if your office needs it:** which staff can see API content, in what circumstances and with what logging? Anthropic's [Trust Center](https://trust.anthropic.com) holds its security reports and certifications.

## 6. How to stop and delete

| When | How |
|---|---|
| Before anything is sent | `fieldcheck run` asks twice: before the token count and before the run. Answer no. `--dry-run` gives a rough cost estimate without sending anything at all. |
| During a run | Ctrl-C stops fieldcheck waiting, but **a submitted batch keeps running at Anthropic.** Cancel it with `ant messages:batches cancel --message-batch-id ID`. The ids are in the run folder's `batches.json`, and `fieldcheck governance` lists them. |
| After a run | Delete each batch: `ant messages:batches delete --message-batch-id ID` ([API reference](https://platform.claude.com/docs/en/api/messages/batches/delete)). Then delete the run folder, reports and exported copies on your side. |
| When the project ends | Revoke the project's API key in the Claude Console. If you close the account, the DPA's 30-day deletion applies (section 3). |

What you can't delete yourself: direct (`mode: sync`) requests, which follow the retention in section 3, and anything Anthropic keeps after flagging or by law.

## 7. Your project

Fill this in. Replace each *italic* prompt.

| | |
|---|---|
| Project and review title | *name* |
| Lead researcher and data custodian | *names and roles* |
| Ethics approval | *committee, reference number, date; or "not human research", with the reason* |
| What the records are | *for example: titles and abstracts from database searches, 2,400 records* |
| Personal information? | *none / authors' names only / yes: describe* |
| Health or other sensitive information? | *no / yes: describe* |
| Did participants consent to overseas processing? | *yes, in the participant information sheet dated ... / no / not applicable* |
| Why that is lawful | *the rule in section 8 you rely on, if personal information is sent* |
| Anthropic organisation and workspace | *names; a separate workspace for this project is recommended* |
| Who holds the API key | *name* |
| Agreement with Anthropic | *Commercial Terms and DPA as published / signed DPA / negotiated terms* |
| Zero data retention | *no / yes, arranged on (date); runs use `mode: sync`* |
| Processing region | *global / us; workspace default set to ...* |
| Monthly spend limit | *amount, set on the organisation or workspace* |
| Where local copies are kept, and who can open them | *for example: university research drive, project folder, access limited to the team* |
| When local copies and batches will be deleted | *date or event* |
| Contact for questions | *name and email* |

**Run facts.** Paste the output of `fieldcheck governance config.yaml` here before the run, and replace it with `fieldcheck governance RUN_FOLDER` afterwards, one block per run.

## 8. Rules that usually matter, by country

For sending research data to an overseas API, one or two rules usually decide it. They mostly apply only to **personal information** (section 2). Each point links the official source, with the date it was checked. Your organisation may be covered by other laws too, such as a state privacy law, a sector rule or a funder's conditions.

### Australia

- **Privacy Act 1988, APP 8 and section 16C** ([legislation](https://www.legislation.gov.au/C2004A03712/latest/text), compilation 104, checked 2026-12-01). Before disclosing personal information to an overseas recipient, an APP entity "must take such steps as are reasonable in the circumstances to ensure that the overseas recipient does not breach the Australian Privacy Principles" (APP 8.1). Under section 16C, the entity can be held accountable for the recipient's breach. APP 8.2 has exceptions, such as informed consent.
- **Is an API call a disclosure?** The OAIC's [APP guidelines, chapter 8](https://www.oaic.gov.au/privacy/australian-privacy-principles/australian-privacy-principles-guidelines/chapter-8-app-8-cross-border-disclosure-of-personal-information) (version updated 3 October 2025; checked 2026-12-01 against an archived copy, because the OAIC site refused automated access) say giving information to an overseas contractor "may be a use, rather than a disclosure" where the entity keeps "effective control" of it. Its example is cloud storage under a binding contract. Whether this covers an AI API is a question for your office.
- **Who APP 8 covers.** Commonwealth agencies, and organisations with annual turnover over $3 million, plus smaller ones that provide a health service and hold health information. Bodies set up under state or territory law, which can include public universities and health services, are generally outside the Act and may fall under **state privacy law** instead. Check which applies to you.
- **No approved-country list yet.** The Privacy and Other Legislation Amendment Act 2024 added APP 8.3, which lets regulations name countries with similar protection. The [Privacy Regulations 2025](https://www.legislation.gov.au/F2025L01377/latest/text) name none (checked 2026-12-01).
- **NHMRC National Statement on Ethical Conduct in Human Research** ([2025 edition](https://www.nhmrc.gov.au/about-us/publications/national-statement-ethical-conduct-human-research-2025), effective from 23 June 2026; checked 2026-12-01). For human research, paragraph 3.1.44 asks for a data management plan covering, among other things, "access, use, analysis, disclosure, storage, retention, disposal, sharing and re-use of data", including "contractual and licensing arrangements". Paragraph 3.1.30 says participant information should cover data management and storage. Put the API in your data management plan and, where participants are involved, in the participant information.

### New Zealand

- **Privacy Act 2020, IPP 12** ([legislation](https://www.legislation.govt.nz/act/public/2020/31/en/latest/), version as at 8 October 2026; checked 2026-12-01). Personal information may go to a foreign person or entity only on one of the listed grounds, such as the person's authorisation after being told the recipient may not protect it to New Zealand's standard, or reasonable grounds to believe the recipient must give "comparable safeguards to those in this Act" (for example, by agreement).
- **Section 11: agents aren't recipients.** When a provider holds or processes information only on your behalf, it is not a use or disclosure. The Privacy Commissioner's [IPP 12 guidance](https://www.privacy.org.nz/assets/New-order/Your-responsibilities/Sending-information-overseas/2020-10-23-Principle-12-Guidance-A715314.pdf) says offshore cloud providers or other agents are not a disclosure "so long as the agent or cloud provider is not using that information for their own purposes". **Question for your office:** given Anthropic's terms (no training, but safety review of flagged content), does Anthropic act only as your agent?

### Singapore

- **Personal Data Protection Act 2012, section 26** ([legislation](https://sso.agc.gov.sg/Act/PDPA2012?ProvIds=pr26-), current version as at 1 December 2026; checked 2026-12-01). "An organisation must not transfer any personal data to a country or territory outside Singapore except in accordance with requirements prescribed under this Act", which ensure "a standard of protection … comparable to the protection under this Act".
- **Personal Data Protection Regulations 2021, regulations 10 to 12** ([legislation](https://sso.agc.gov.sg/SL/PDPA2012-S63-2021?ProvIds=pr10-), checked 2026-12-01). The recipient must be bound by "legally enforceable obligations" giving comparable protection: a law, a contract, binding corporate rules, or a recognised certification (CBPR or PRP). Consent works only after a written summary of how the data will be protected. Unlike New Zealand, using a service provider overseas still counts: the PDPC's [cloud guidance](https://www.pdpc.gov.sg/-/media/Files/PDPC/PDF-Files/Advisory-Guidelines/AG-on-Selected-Topics/Chapter-8-9-Oct-2019.pdf) (2019) says the organisation stays responsible "regardless of whether the CSP is located in Singapore or overseas". **Question for your office:** does Anthropic's DPA count as a comparable contract, given that it names transfer terms only for the EU, UK and Switzerland?

### Japan

- **Act on the Protection of Personal Information (APPI), Article 28** ([official English translation](https://www.japaneselawtranslation.go.jp/en/laws/download/4241/09/h15Aa000570305en14.0_r3A37.pdf), linked from the [Personal Information Protection Commission](https://www.ppc.go.jp/en/legal/); checked 2026-12-01). Before providing personal data to a third party in a foreign country, a business must get the person's consent, after telling them about that country's protection system and the recipient's measures. The exception is a recipient that has a system for "equivalent measures", set by the Commission's rules, such as a contract, with ongoing checks. The EU and the UK are designated as equivalent; the US is not. Before 2022 this was Article 24.
- **Outsourcing counts.** The Commission's [guidelines on transfers abroad](https://www.ppc.go.jp/personalinfo/legal/guidelines_offshore/) (in Japanese) treat entrusting processing to a business overseas as a transfer under Article 28. Its [FAQ on generative AI](https://www.ppc.go.jp/all_fad_index/fad2-3-3-q1/) says a business putting personal data into a prompt should confirm the provider won't use it for machine learning.
- An amendment promulgated in July 2026 had no confirmed start date when checked. **Question for your office:** does it change anything for you?

### India

- **Digital Personal Data Protection Act 2023, section 16** ([Act](https://www.meity.gov.in/static/uploads/2024/06/2bf1f0e9f04e6fb4f8fef35e82c42aa5.pdf); checked 2026-12-01). "The Central Government may, by notification, restrict the transfer of personal data by a Data Fiduciary for processing to such country or territory outside India as may be so notified." Transfers are allowed unless a country is restricted. Stricter sector rules still apply (section 16(2)).
- **Not in force yet.** Under the [commencement notification](https://www.meity.gov.in/static/uploads/2025/11/c56ceae6c383460ca69577428d36828b.pdf) of November 2025, section 16 and most duties start 18 months after publication, around May 2027. The [DPDP Rules 2025](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf) (rule 15) let the government set further conditions on data reaching a foreign state. The Act also has an exemption for research, archiving and statistics where the data isn't used for decisions about a person and the Rules' standards are met (section 17(2)(b), rule 16).
- **Not verified:** whether any country has been restricted under section 16. None was found, which isn't proof there is none.

### Indonesia

- **Law No. 27 of 2022 on Personal Data Protection, Article 56** ([official text, in Indonesian](https://peraturan.bpk.go.id/Download/224884/UU%20Nomor%2027%20Tahun%202022.pdf); checked 2026-12-01). A controller sending personal data abroad must make sure the recipient's country has protection "setara atau lebih tinggi" (equal or higher). If not, there must be adequate and binding safeguards, such as a contract. If neither, the person's consent is needed. The law's two-year adjustment period ended on 17 October 2024.
- **Not verified:** an implementing government regulation on transfers has been reported, but it couldn't be confirmed on an official government site. **Question for your office:** what does the current implementing regulation require?

### Philippines

- **Data Privacy Act of 2012 (Republic Act 10173), section 21** ([text on the Supreme Court E-Library](https://elibrary.judiciary.gov.ph/thebookshelf/showdocs/2/50253); checked 2026-12-01, because the National Privacy Commission and Official Gazette sites refused automated access). A controller "is responsible for personal information under its control or custody, including information that have been transferred to a third party for processing, whether domestically or internationally", and must "use contractual or other reasonable means to provide a comparable level of protection". There is no approval step: the sender stays accountable, so the contract (here, Anthropic's DPA) matters.
- **Not verified:** the National Privacy Commission's model contractual clauses for cross-border transfers (Advisory 2024-01, voluntary) couldn't be opened. **Question for your office:** should you use them?

### Questions to settle with your office

1. Is any of the text personal information? Is any of it sensitive (health, ethnicity, beliefs)?
2. Which law covers your organisation: national, state or sector?
3. Is sending text to the API a disclosure or transfer under that law, or a use through an agent?
4. If it is, which ground do you rely on: consent, a contract, comparable protection, or an exception?
5. Does your ethics approval, participant information or data management plan cover overseas processing by an AI provider?
6. Is US-only processing (`inference_geo: us`) needed, or is `global` acceptable?
7. Is up to 29 days' storage of batches acceptable, or do you need zero data retention and `mode: sync`?

## 9. Procurement notes for a nonprofit buying API access

- **The agreement.** Signing up in the Claude Console accepts the [Commercial Terms](https://www.anthropic.com/legal/commercial-terms), which incorporate the [DPA](https://www.anthropic.com/legal/data-processing-addendum) by reference. Anthropic can update the Terms with 30 days' notice, or at once where the law changes. Anthropic explains [how to view and sign the DPA](https://privacy.claude.com/en/articles/7996862-how-do-i-view-and-sign-your-data-processing-addendum-dpa) if your office wants a signed copy. The DPA's transfer terms cover the EU, UK and Switzerland, and name no Asia-Pacific country.
- **Zero data retention** is arranged through [Anthropic's sales team](https://claude.com/contact-sales), for each organisation. It rules out Message Batches, so fieldcheck runs cost about twice as much (`mode: sync`). Ask whether it is offered to an organisation of your size.
- **Spending caps.** Organisations on the Start, Build and Scale usage tiers have a monthly spend cap of US$500, US$1,000 and US$200,000. Custom-tier organisations arrange limits with Anthropic. You can also set a lower limit for the organisation and for each workspace, in the Console under [Spend limits](https://platform.claude.com/settings/spend-limits). When a limit is reached, requests are refused until the next month or until you raise it. Batches may go slightly over a workspace limit. ([Rate limits](https://platform.claude.com/docs/en/api/rate-limits), checked 2026-12-01.)
- **fieldcheck's own check.** Every run shows an estimate and a worst case and asks before spending. For scale, the case-study runs cost US$0.10 to US$3.25 per 1,000 abstracts, depending on the model ([DECIDING.md](DECIDING.md#4-what-it-costs)). Billing is in US dollars.
- **One workspace per project.** A [workspace](https://platform.claude.com/docs/en/manage-claude/workspaces) gives the project its own API keys, spend limit and region settings, and keeps its batches apart from other projects'.
- **Through a cloud provider.** Claude is also sold through cloud marketplaces such as AWS, which some organisations can buy through existing agreements. Their terms and regions differ, and fieldcheck doesn't support them yet.
- **Ask Anthropic, if it matters to you:** nonprofit or research pricing; whether its DPA meets your country's transfer rules; which staff can access API content; how it handles a data breach and how fast it would tell you (the DPA's section G covers security breaches).

---

*Found an error, or a rule that has changed? Please open a [GitHub issue](https://github.com/Enlitened/fieldcheck/issues).*
