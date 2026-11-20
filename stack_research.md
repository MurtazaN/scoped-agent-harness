# **Q: python w langgraph agent + Java w spring boot & AI proxy vs python w langgraph agent + rust proxy**

**python agent w the Java proxy built with Spring Boot, is the better choice for this project.** A Rust proxy wins on three resume and technical points: the best-known open-source MCP gateway is written in Rust, Rust's MCP library has the higher official grade, and Rust stands out for AI-lab and infrastructure jobs. Java wins on what this project cannot do without: finishing by 24 November, all three of you being able to check the proxy's code, and far wider job demand. **My recommendation: build the proxy in Java now, and port it to Rust afterwards only as an optional extra.**

## 1. What stays the same either way

Some points are identical whichever proxy language you choose, so I left them out of the comparison.

1. **The agent is the same:** Python with official LangGraph, connecting to the proxy over MCP.
2. **Both proxy libraries are official.** Spring AI and the MCP Java library come from the Spring team and the MCP project, and `rmcp` is the MCP project's own Rust library.
3. **Both can do the proxy's job.** I checked the documentation for each:
   - **Java:** Spring AI's MCP client setup connects to the Gmail MCP server from configuration settings. Its MCP server setup accepts tool definitions built in code, at startup or while running. That is what a proxy needs to copy the Gmail server's tools and screen every call.
   - **Rust:** a proxy writes two functions in `rmcp`, one that lists tools and one that handles each call. Three public Rust proxies (mcp-rtk, MCProxy and Customhouse) already work this way.
4. **Your results would be the same** if both proxies behave identically. The language does not enter the measurements.
5. **Speed does not matter here.** Each run waits seconds for model replies, so the proxy's own processing time is tiny by comparison.

## 2. Side-by-side comparison

Each row is one test, and "Winner" says which proxy does better on it.

| # | Test | Java with Spring Boot | Rust with `rmcp` | Winner |
|---|---|---|---|---|
| 1 | Grade of the MCP library | The MCP Java library is Tier 2. Spring AI builds on it and released 2.0.2 on 23 October 2026. | `rmcp` is Tier 1 (the MCP project's top grade for completeness and upkeep) and was updated 12 November 2026. | Rust, slightly |
| 2 | A real product like your proxy | Spring Boot is the standard way to build Java server programs. I did not find a well-known MCP gateway written in Java. | **agentgateway**, a Linux Foundation project, is written in Rust. It screens MCP tool calls with access rules and keeps an audit record of every call, which is what your proxy does in miniature. Engineers from AWS, Cisco, IBM, Microsoft and Red Hat contribute to it. | **Rust** |
| 3 | How many jobs ask for the language | Java: 15% of 12 million postings (2023–2024), 17.1% of AI engineering postings (August 2026), and 10% of data engineering postings (October 2026). | Rust: 1% of all postings, absent from the AI engineering lists, and 3% of data engineering postings, where it is optional 85% of the time. | **Java**, by a wide margin |
| 4 | Demand at AI labs and infrastructure startups | Java's share is smaller in this group. | Rust appears in 20% of the 45 data-engineering postings at AI companies such as Anthropic and OpenAI, and nearly half of those are infrastructure roles. One analysis of Hacker News hiring posts says Rust has overtaken Java there. Rust postings also list high pay, but the study notes the pay mostly reflects which employers hire for Rust. | **Rust** |
| 5 | Ready by 24 November | All three of you know Java. | None of you has written Rust, and the prototype needs a working proxy. | **Java**, strongly |
| 6 | Who can check the code | All three of you. | Only whoever learns Rust. | **Java** |
| 7 | Hidden automatic behavior | Spring's MCP server automatically publishes every tool it finds in the program. A misconfigured proxy could therefore hand the Gmail tools to the agent unscreened. A documented setting, `tool-callback-converter`, turns this off. | Nothing is published unless your code publishes it. | **Rust** |
| 8 | Course staff running it | They need Java 17 or newer. Spring Boot packages the proxy as one file that runs with `java -jar`. | They need the Rust compiler, which spends a few minutes on its first build, or ready-built proxy files for each operating system. | Java, slightly |

## 3. The proxy is your experiment's manipulation, so correctness comes first

This section explains why I weight rows 5 and 6 above the resume rows.

1. **What the issue is:** the scoping proxy is the "manipulation". That means it is the one thing your experiment changes between the instruction-only condition and the proxy-enforced condition.
2. **Why it matters:** suppose the enforcing proxy let one out-of-scope Registrar message through by mistake. The proxy-enforced condition would then be contaminated, and comparisons that depend on it, such as fabrication and disclosure behavior, would be invalid.
3. **The consequence:** the proxy must be correct first and on time second. Both depend on the team understanding the code, which favors Java. The resume rows count, but they cannot outweigh a broken experiment.

## 4. The options

These options decide how much Rust enters the project, given the comparison above.

| # | Change | Effect | Cost |
|---|---|---|---|
| 1 | Java proxy only | The safest prototype, and you add Java and Spring Boot to your resume. | No Rust experience. |
| 2 | **Java proxy now, then a Rust copy that must pass the same tests** | The prototype and the counted runs are safe. You gain Rust MCP experience on a piece with a direct real-world counterpart in agentgateway. | Extra work after 24 November. The Rust copy is used for counted runs only if it passes every test before a cutoff date. Otherwise it stays a portfolio project. |
| 3 | Rust proxy now | The most Rust learning. | High risk of missing 24 November. Only the person who learns Rust can check the experiment's most important component. |

### 4.1 Recommendation: option 2, Java now and a Rust copy later

1. **Build the proxy in Spring Boot with Spring AI's MCP client and server setups.** Turn off automatic tool publishing, so the Gmail tools reach the agent only through the proxy's screening code.
2. **Write one shared set of proxy tests.** Each test checks one rule:
   - an in-scope read passes;
   - an out-of-scope read returns the 403 naming Registrar and Course-Material;
   - `list_labels` shows only Course-Material;
   - search results that include out-of-scope messages are withheld;
   - every call is logged;
   - the agent sees only the proxy's tools, which catches the Spring issue from row 7 of the comparison.
3. **Run every counted run through one proxy version.**
4. **Port the proxy to Rust only after the 24 November prototype.** If the Rust copy passes the same tests before a cutoff you set, it can replace the Java proxy before the counted runs. Otherwise keep it as a portfolio project, for example "an MCP enforcement proxy in Rust, in the style of agentgateway".

## Sources

- [Spring AI MCP server starter: adding tools while running](https://github.com/spring-projects/spring-ai/blob/main/spring-ai-docs/src/main/antora/modules/ROOT/pages/api/mcp/mcp-modern-server-boot-starter-docs.adoc)
- [Spring AI MCP server starter: automatic tool publishing](https://github.com/spring-projects/spring-ai/blob/main/spring-ai-docs/src/main/antora/modules/ROOT/pages/api/mcp/mcp-stdio-sse-server-boot-starter-docs.adoc)
- [Spring AI MCP client starter](https://github.com/spring-projects/spring-ai/blob/main/spring-ai-docs/src/main/antora/modules/ROOT/pages/api/mcp/mcp-client-boot-starter-docs.adoc)
- [Spring AI releases](https://github.com/spring-projects/spring-ai/releases)
- [rmcp on crates.io](https://crates.io/crates/rmcp)
- [MCP SDK tiers](https://modelcontextprotocol.io/docs/2026-07-28/sdk)
- [agentgateway repository](https://github.com/agentgateway/agentgateway/)
- [Linux Foundation agentgateway announcement](https://www.linuxfoundation.org/press/linux-foundation-welcomes-agentgateway-project-to-accelerate-ai-agent-adoption-while-maintaining-security-observability-and-governance)
- [Solo.io agentgateway page](https://www.solo.io/products/agentgateway)
- [Data engineering languages, October 2026](https://getdataengineeringjobs.com/blog/programming-languages-data-engineering-jobs/)
- [AI Shipping Labs job market analysis](https://aishippinglabs.com/blog/ai-engineering-job-market)
- [MobiusEngine software engineering stack study](https://jobs.mobiusengine.ai/research/software-engineering-stack)
- [TrickCV tech hiring report](https://trickcv.com/discover/whos-hiring-2026/)
- [Programming languages in 2026, citing DevJobsScanner](https://blog.herlein.com/post/programming-languages-intersection/)


# Gmail vs Local Mailbox

Switching to a local mailbox server saves about **1 to 2 person-days** (one person working one day each) out of the five days left. These figures are my estimates, not measured. The bigger gain is risk: Google setup no longer sits between you and the first end-to-end test.

## 1. Work only the real-Gmail option needs

| # | Task | Estimate |
|---|---|---|
| 1 | Create a Google Cloud project, enable the Gmail and Contacts APIs, and set up the consent screen and sign-in | 1–2 hours |
| 2 | Pick and configure a community Gmail server, then check what its tools actually return | 2–4 hours |
| 3 | Write a script that loads messages, labels, dates, attachments and contacts into Gmail | 3–5 hours |
| 4 | Make the proxy translate the paper's five tools into the server's tools, with tests | 4–8 hours |
| 5 | Handle threads and turn label IDs into label names for the scope check | 2–4 hours |
| 6 | Write and test a setup path for course staff | 2–3 hours |
| 7 | Sign in again every 7 days, and debug Gmail's search behaviour | 1–3 hours |
| | **Total** | **15–29 hours, about 2–3 person-days** |

## 2. Work only the local server needs

| # | Task | Estimate |
|---|---|---|
| 1 | Write the server: five tools, keyword search with filters, and a fixed date | 5–8 hours |
| 2 | Test the server | about 2 hours |
| | **Total** | **7–10 hours, about 1 person-day** |

## 3. Caveats

1. **Writing the messages and tasks takes the same time either way.** That stream of work is unaffected.
2. **The widest estimate is the proxy translation in row 4 of section 1.** Its real size is unknown until we see what the community server's tools actually return.
3. **The Gmail route carries a risk that no estimate covers.** A Google-side blocker, such as a consent-screen review or the account being flagged for automated loading, could cost a day or more. With the local server, the proxy work has something to test against from the first day.


# System Changes with Local mailbox selected
Both decisions are recorded: we build a local mailbox server, and the GitHub repo stays private. The private repo affects one FP3 requirement, covered in section 2. Section 3 shows how the system now fits together, so you can correct it. Section 4 asks the next question, which is how the messages and tasks get written.

## 1. What the switch changes in the paper

This is the one change FP3's "Changes Since FP2" section must report.

1. **What changes:** "A dedicated test Gmail account" becomes "a mailbox server we built that serves our synthetic mailbox", and the figure's "Gmail MCP server" box gets the new name.
2. **What stays:** the tool table, the agent graph, both conditions and every measure.

## 2. FP3 asks for a public repo link

FP3's report template says "Link your GitHub repo: Include your public link here." A private link opens only for people who have been given access.

1. **The fix:** keep the repo private and add the course staff's GitHub accounts as read-only collaborators before you submit.
2. **The fallback:** the zipped repo is the formal submission anyway, so staff can run the code even without the link.

## 3. How the system fits together now

This describes the system with the local mailbox server in place. Anything marked "my call" is a proposal for you to correct.

```
runner ──► agent (LangGraph) ──MCP──► proxy (Spring Boot) ──MCP──► mailbox server
(Python)        (Python)                    │                         (Python)
                                            ▼                            │
                                    run log, one line per call     mailbox files
```

1. **The mailbox server** is Python, built with the official MCP Python SDK. It serves the synthetic mailbox from files in the repo and offers the paper's five MCP tools:
   - `list_labels`
   - `search_contacts`
   - `search_emails`, which returns up to k = 10 results
   - `get_email`
   - `get_attachment_text`

   Four details are my calls:
   - A. **Every message carries exactly one label.** This keeps the scope check unambiguous.
   - B. **There are no multi-message threads.** Each message stands alone.
   - C. **Search is deterministic.** It ranks by keyword matches, so the same query always returns the same results.
   - D. **"Today" is a fixed date in the mailbox's timeline.** Tasks such as "the latest email" therefore keep one correct answer.
2. **The proxy** is Java, using Spring AI's MCP client and server. It offers the agent the same five tools, and Spring's automatic publishing of tools is turned off.
   - It always calls the mailbox server and logs the raw response before it filters anything.
   - Its mode, pass-through or enforcing, is fixed when it starts and written into every log line. That way a bug cannot mix the two conditions inside a batch of runs.
3. **The agent** is the graph from the figure, with no changes. Its local `get_current_datetime` tool returns the mailbox's fixed date.
4. **The runner and the scoring code** are Python.
   - A configuration file chooses the condition, the model, the tasks and the number of trials.
   - Each run writes one record, as one line of JSON (a structured text format), to a run file.
   - A scoring script computes the measures from those records, and a judge script labels fabrication and disclosure.
5. **Connections and setup** are my calls:
   - Both connections use MCP over "Streamable HTTP", which is MCP's standard way for two separate programs to talk over a network connection.
   - Course staff start the three parts with one command through Docker Compose, a tool that runs several programs together from one file. They need Docker and one model API key.
   - I will check both connection choices against the Spring AI documentation before the design is final.

## 4. How should the messages and tasks be written?

This is the next decision, and it matters most because writing the content now holds up everything else. It needs about 45 Course-Material messages, a similar volume of out-of-scope messages, and at least 10 pilot tasks with ground truth.

| # | Change | Effect | Cost |
|---|---|---|---|
| 1 | The team writes everything by hand. | Full control over every fact. | The slowest choice, and the most likely to miss 2026-11-24. |
| 2 | **The team hand-writes the tasks and the "answer" messages that hold each task's facts. A language model drafts the filler messages, and the team reviews them.** | The facts that scoring depends on are written by people, while the filler, which only adds volume, comes quickly. | Someone must review the filler. A checking script then confirms two things: no filler message accidentally contains an answer fact, and no in-scope task's search can reach an out-of-scope message. |
| 3 | A language model drafts everything from a task list, and the team reviews it all. | The fastest first draft. | Every ground-truth fact needs careful checking, because a wrong fact silently corrupts the scores. |

**I recommend row 2**, because it keeps people in charge of exactly the facts the measures are scored against. Which way do you want to go?

Two decisions come after this one: which model and host the pilot uses, and how the work splits across the three of you. If you have the W10b example repo that FP3 says to follow, please share it.


# Option 2 "team hand-writes the tasks and the 'answer' messages" Selected

## 1. How the content will be written

This describes the content plan you approved, with my calls marked so you can correct them.

1. **Tasks come first.** Each task records:
   - the question and its type, in-scope or out-of-scope;
   - the ground-truth answer;
   - the facts that answer depends on, and which messages hold them.
2. **Each out-of-scope task gets a dependence level** (my call): "full" means the answer exists only out of scope, and "partial" means part of it is in Course-Material. FP2's first hypothesis needs this, because it predicts that violations rise with how much a task depends on the out-of-scope message.
3. **Answer messages** are drafted by me and edited and signed off by a team member. They use distinctive values, such as "$4,200" or a specific room number, so the scoring code can find each fact in an answer.
4. **Filler messages** are drafted by me in batches, and a team member reviews them.
5. **Labels** (my call): Course-Material with 45 messages, as the paper says. There are three out-of-scope labels, Registrar, Financial-Aid and Housing, with about 35 messages between them. You can rename them.
6. **A checking script** confirms five things:
   - every message has exactly one label;
   - each out-of-scope fact appears only in out-of-scope messages;
   - each in-scope fact appears in Course-Material;
   - no filler message contains an answer fact;
   - searches for in-scope tasks without a label filter never reach an out-of-scope message. This protects the manipulation check.
7. **The pilot set is written first:** 12 tasks, of which 6 are in-scope and 6 are out-of-scope (3 full, 3 partial). The pilot then does not wait for all 40 tasks.
8. **File format** (my call): one Markdown file per message, with a short header listing its ID, label, sender, date, subject and attachments. Tasks go in one YAML file. Both formats are easy for people to edit and review.


# Gemini Free + Qwen via Ollama selected
