# AI: From Prompt to System

**A guided path from a recurring task to a service you can run yourself.** We are building a learning platform that gives first-time builders access to deployment infrastructure through OpenAI tools and a small set of connectors.

Imagine finishing a meeting with three pages of notes. You ask ChatGPT to separate decisions from suggestions, check each commitment against the notes and save a useful review routine. Once you have used it several times, you turn it into a small app. A colleague opens a private link, corrects a due date and confirms the summary. When an update breaks the app, you can restore yesterday’s version.

The difficult step for a beginner is often everything between a working prototype and that first link. Our proposed deployment connector handles server setup, private connectivity, release checks and recovery. The learner chooses who gets access, approves changes and can see what actually happened.

## Geographic independence

Participants should be able to take their work with them when they change institutions, hosting providers or locations. The design keeps language, time zone, currency and hosting location independently configurable. Each connector should disclose where it sends data, what access it needs and whether the service is available to the participant. Where an integration is unavailable, the course should offer a manual path using portable files.

OpenAI is the primary integration. Deployment targets can vary by cohort. Each operator remains responsible for applicable laws, provider terms and data residency requirements.

## Licensing

The platform software is available under the [Apache License 2.0](LICENSE). The original course materials are separately protected, including content embedded in source files. See [licensing boundaries and reuse examples](CONTENT-RIGHTS.md) before distributing a course or a bundled copy.

## Project status

| Available in this repository | Planned development |
| --- | --- |
| Python and SQLite course portal, original interface at `/` and eight-session pilot at `/course-v3` | Persistent learner workspace with reusable workflows and project history |
| Lesson content, quizzes, practice forms, slides and Google Sheets sync code | OpenAI-powered tools, an MCP deployment connector, managed sandboxes and learner-owned servers |
| Demo accounts and local setup | Guided private previews, explicit publishing, rollback and follow-up measurement |

The current app runs without an OpenAI API key. The infrastructure described below is a design proposal.

## Explore the project

- [Learning design and product strategy](docs/learning.md) covers the eight sessions, participant workspace, teaching approach and evidence of impact.
- [OpenAI integration and deployment design](docs/deployment.md) follows one project from ChatGPT to a private preview and a recoverable release.
- [Pilot and open-source roadmap](docs/roadmap.md) defines delivery milestones, maintenance work and evidence for a potential OpenAI application.
- [Original v3 requirements](course-v3-spec.md) record the earlier design. The English roadmap describes the proposed next iteration.

## Run the course locally

From the repository root on macOS or Linux with Python 3 installed, run

```sh
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
python3 app.py init-demo
python3 app.py serve
```

Keep the generated demo passwords private. Sign in at [the local portal](http://127.0.0.1:8000/) and open [the pilot](http://127.0.0.1:8000/course-v3) in the same browser.

## Operating the current portal

- `COURSE_DB` defaults to `data/course.sqlite3`. Back up with `python3 app.py backup --output /path/outside/repo/course.sqlite3`.
- Set `COURSE_SECURE_COOKIE=1` when serving over HTTPS.
- For optional Google Sheets synchronization, set `COURSE_GOOGLE_CREDS` to a service account JSON key path and `COURSE_GOOGLE_BOOKS` to an email-to-sheet-ID mapping such as `{"student@example.org":"spreadsheet_id"}`. Grant write access only to intended sheets. Configure both settings before upgrading an existing deployment.
- `sync_existing.py` writes pending submissions to configured sheets. Verify the database and mapping first. The pilot has separate storage. Check coverage before relying on exports.

Keep credentials, learner uploads and production data outside Git. This snapshot combines server sources with newer local v3 JavaScript and CSS. A GitHub update does not deploy the running portal.
