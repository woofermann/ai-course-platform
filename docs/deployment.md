> Scope: the separate introductory vibe coding course. Foundation learners use existing tools.

# From a first prompt to a running service

[Project home](../README.md) · Proposed infrastructure · First reference app — meeting follow-up

## What the learner sees

1. **Try the task.** Open a fictional meeting transcript in ChatGPT. Ask for decisions, owners and deadlines with a supporting quote for each. Leave missing dates blank. Compare the draft with the source.
2. **Make it repeatable.** Save the review instructions as a skill. Run a second example with a tentative date. If the date becomes a firm commitment, revise the skill before building.
3. **Describe the app.** Give the intended audience, purpose, essential functions and a rough visual preference. ChatGPT prepares a design prompt. Review the prototype, request changes, then approve a plain-language specification.
4. **Build.** Use Codex to produce a small service, tests and a versioned source package from the approved specification. Download the ZIP and keep the Git revision. The app calls the OpenAI API from its backend to propose decisions. A person approves the final list.
5. **Choose a destination.** Start in a course sandbox or connect a server you control. The portal shows the owner, region, expected cost, access policy and expiry before provisioning.
6. **Preview.** Approve a private deployment. Watch build, start and health checks. Open the link as a permitted viewer and run the sample. The portal reports the verified revision and last check time.
7. **Operate.** Invite a reviewer, publish separately if appropriate, restore a previous release, download the source or disconnect the environment. Explain who pays for ongoing use and what happens at expiry.

## OpenAI responsibilities

| Surface | Proposed use | Boundary |
| --- | --- | --- |
| ChatGPT | Collect goals, explain trade-offs, review examples and design | Ask before sharing a document or changing a live service |
| Official plugins and connected apps | Use available GitHub and Google Drive integrations to select a repository or a document | Show granted scope and source. Offer manual upload or export where unavailable |
| Codex | Implement the approved spec, inspect changes, run checks, prepare fixes and release notes | Build in isolation and require review before release |
| Skills | Package repeatable instructions, fixtures and expected outcomes for briefing, review and recovery | Version with the project. Instructions confer no permissions |
| Project plugin and MCP server | Expose narrow deployment tools to supported OpenAI clients | The server enforces identity, policy, quotas and approvals on each call |
| Responses API | Power the participant app’s runtime feature with a configured OpenAI model | Store keys server-side, validate structured results and cap usage per project |

Use a supported OpenAI model as the default. Record model ID, prompt version, latency, cost and corrections on synthetic examples before changing defaults. Track API and hosting budgets separately from individual subscriptions. Verify plugin availability for each cohort. No learner needs to paste a secret into a conversation.

## Connection options

**Managed sandbox.** A teacher allocates a quota. The platform creates an isolated project with an expiry, private endpoint and no access to the course database. Run untrusted builds separately from the portal, without host mounts, privileged containers or production credentials. Apply CPU, memory, network and storage limits. Provide an export window before cleanup.

**Learner-owned server.** A guided setup checks ownership and prerequisites. An administrator reviews a one-time enrollment step on the host. A dedicated worker pairs through a short-lived, single-use code and establishes an authenticated outbound tunnel. Bind that identity to one project and destination. Show last heartbeat, reconnect with backoff and expire stale sessions. A disconnect stops new operations. Revoke the binding and worker credentials on removal.

**SSH option.** For hosts that require SSH, use a dedicated restricted deployment account, verified host identity and short-lived credentials. A supervised connection can reconnect after interruption. Stop on host-key changes and require independent verification. Keep access private. The learner can check connection status and revoke access without managing a terminal session.

The tunnel carries management traffic. Publishing a web endpoint is a separate decision. A private preview requires authentication even if someone forwards its URL.

## Proposed MCP tool contract

| Tool | Inputs | Observable result |
| --- | --- | --- |
| environment_status | project | Connection state, owner, quota, expiry and last check |
| plan_preview | project, immutable revision, target | Plan ID, artifact digest, changes, estimated cost and expiry |
| deploy_preview | plan ID, approval reference, request ID | Job ID, then a verified private URL or a recovery action |
| inspect_release | project, job ID | Health, revision, redacted logs and next step |
| publish_release | verified release, audience, fresh approval | Endpoint and independently checked access policy |
| rollback_release | project, prior revision, approval | Restored revision and verification result |
| disconnect_target | target, approval | Revocation receipt and remaining resources |

Authenticate the caller and authorize project ownership on every operation. Bind approvals to the exact action, artifact, target, audience and expiry. Reject stale plans and cross-project references. Deduplicate retries by request ID. Treat uploaded files, model output and logs as untrusted input. Never expose a general shell tool. Keep an audit trail without tokens or raw meeting content.

If a health check fails, keep the previous release serving. If the connection drops, reconcile the job before retrying. If a data migration cannot be reversed, block automatic rollback and surface the backup and recovery procedure. A successful build alone cannot mark a service live.

## Official implementation references

[Plugins](https://developers.openai.com/plugins) · [Skills](https://learn.chatgpt.com/docs/build-skills) · [MCP tools](https://developers.openai.com/api/docs/guides/tools-connectors-mcp/) · [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart/)
