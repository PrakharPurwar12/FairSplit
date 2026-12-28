# FairSplit

**FairSplit** is a full-stack project-management application for assigning work more fairly across a team. It combines project and task tracking with skills-aware allocation, task-risk prediction, project analytics, invitations, and notifications.

[Repository](https://github.com/PrakharPurwar12/FairSplit) · [Live demo](https://fair-split-5w3v.vercel.app/) · [API health check](https://fairsplit-backend-e67j.onrender.com/api/health/) · [Report an issue](https://github.com/PrakharPurwar12/FairSplit/issues)

> The frontend and backend URLs above are the deployment targets checked by the repository’s CI workflow. The live application requires a configured backend and may require an account to use protected features.

![FairSplit overview](docs/assets/banner.png)

## The problem

Project leads must balance capacity, skills, priorities, deadlines, and the risk of late delivery. When those decisions live in disconnected spreadsheets or are made ad hoc, some contributors can become overloaded while tasks are assigned without an appropriate skill match.

FairSplit centralizes those inputs. A manager can create projects and tasks, record team skills and availability, invite collaborators, allocate tasks using a transparent scoring method, and review workload and risk signals in one application.

## Features

- **Projects and teams:** Create projects, add members, assign roles, and invite people by email with preview, acceptance, cancellation, and resend flows.
- **Task lifecycle:** Create, update, assign, and track tasks through `To Do`, `In Progress`, `Review`, and `Completed` states. Tasks include estimates, difficulty, priority, deadlines, required skills, and completion progress.
- **Skills-aware allocation:** Generate project allocations using skill match, current estimated workload, and a fairness penalty for prior assignments. The allocator applies a 40-hour workload cap for eligible members.
- **Risk prediction and reassignment support:** A bundled scikit-learn model returns low/medium/high risk, confidence, and class probabilities. High-risk assigned tasks can receive a candidate reassignment recommendation.
- **Analytics and notifications:** Review project completion, task-status and risk distributions, member workload metrics, and notifications for project, task, assignment, and high-risk events.
- **Authentication and onboarding:** Register and sign in with JWTs, optionally configure Google or GitHub OAuth, then complete a profile/onboarding flow.
- **Operations support:** Docker Compose runs the application stack locally. Terraform, Puppet, Ansible, Nagios, and remediation scripts are included for the repository’s infrastructure and monitoring workflow; see the linked operations documentation below.

## Use cases

- A delivery manager distributes sprint work based on team capacity and relevant skills.
- A project lead reviews high-risk tasks before a deadline and investigates reassignment options.
- A small engineering team tracks projects, task progress, and invitations without maintaining separate allocation spreadsheets.
- An operations-focused deployment uses the included infrastructure, configuration-management, monitoring, and remediation material as a starting point for its own environment.

## Architecture

```mermaid
flowchart LR
    subgraph compose[Docker Compose]
      Nginx[Nginx] --> FE[React + Vite frontend]
      Nginx -->|/api| API[Django REST API]
      API --> DB[(PostgreSQL)]
    end

    User[Team member or manager] --> Nginx
    FE -->|/api, JSON, JWT| API

    API -. local fallback .-> SQLite[(SQLite)]
    API --> ML[scikit-learn risk model assets]
    API --> Email[SMTP or Brevo email API]
    FE --> OAuth[Google or GitHub OAuth]
    API --> OAuth

    subgraph operations[Operations material]
      TF[Terraform] --> AWS[AWS resources]
      Puppet[Puppet] --> Hosts[Managed hosts]
      Nagios[Nagios] --> Ansible[Ansible remediation]
      Ansible --> Hosts
    end
```

The React app uses a development proxy for `/api`; the Django service exposes the REST API and persists application data. The backend loads the trained model files in `backend/ml/models/` when it evaluates risk. Docker Compose runs PostgreSQL, Django/Gunicorn, and the built frontend served by Nginx.

## Screenshots

The repository already contains the following product media; no generated screenshots are used here.

| Landing experience | Task-allocation interface preview |
| --- | --- |
| ![FairSplit landing experience](docs/assets/demo.gif) | ![FairSplit task allocation preview](frontend/public/assets/hero/task_allocation_mock.png) |

The task-allocation image is the FairSplit-branded UI preview used by the landing-page showcase. The working application routes include project, task, analytics, allocation, notification, profile, and onboarding screens.

## Technology stack

| Area | Technology | How it is used here |
| --- | --- | --- |
| Frontend | React 19, Vite, React Router | Single-page interface, client-side routes, and local development server/build pipeline. |
| UI | Tailwind CSS, Framer Motion, Lucide React | Styling, animations, and icons used by the frontend. |
| API | Python 3.12, Django, Django REST Framework | REST endpoints, authentication-aware permissions, serialization, and business logic. |
| Authentication | Simple JWT, django-allauth | JWT access/refresh tokens; optional Google and GitHub OAuth configuration. |
| Data | PostgreSQL 16 / SQLite | PostgreSQL is used by Docker Compose and production-oriented configuration; SQLite is the Django fallback when no database configuration is supplied. |
| ML | scikit-learn, pandas, NumPy, joblib | Loads the bundled model and encoders to calculate task-risk predictions. |
| Serving | Gunicorn, Nginx, Docker Compose | Serves Django in containers and serves the frontend’s production build. |
| Delivery and operations | GitHub Actions, Terraform, Puppet, Ansible, Nagios | CI validation plus infrastructure, configuration, monitoring, and remediation material in their respective directories. |

## Repository layout

```text
.
├── frontend/       React/Vite application
├── backend/        Django API, ML model assets, and requirements
├── docs/           Deployment, architecture, security, testing, and media
├── terraform/      Infrastructure-as-code configuration
├── ansible/        Deployment, backup, restore, and remediation playbooks
├── puppet/         Host configuration manifests and modules
├── nagios/         Monitoring configuration and plugins
├── remediation/    Event-handler and recovery scripts
├── scripts/        Bootstrap, demo, security, and validation utilities
├── docker-compose.yml
└── .env.example    Safe environment-variable template
```

## Prerequisites

Choose one of the following local workflows:

- **Docker workflow (recommended):** Docker Engine with Docker Compose v2.
- **Native workflow:** Python 3.12 and Node.js 20 or later. PostgreSQL is optional for native development because Django can use SQLite when database variables are not configured.

For the infrastructure directories, use the tooling declared in those directories and their documentation rather than assuming a cloud account or credentials are available locally.

## Local setup

### Option A: Docker Compose

1. Clone the repository and enter it.

   ```bash
   git clone https://github.com/PrakharPurwar12/FairSplit.git
   cd FairSplit
   ```

2. Create a local configuration file from the safe template. Never commit the resulting `.env` file.

   ```bash
   cp .env.example .env
   ```

   On PowerShell:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Review `.env` and replace placeholders only with local or managed-secret values. The Compose configuration supplies development defaults for PostgreSQL if variables are omitted.

4. Build and start the stack.

   ```bash
   docker compose up --build
   ```

5. Open the frontend at <http://localhost>. The API health endpoint is <http://localhost:8000/api/health/>.

   Stop the stack with `docker compose down`. This does not remove the named database volume.

### Option B: Native development

1. Set up the backend from the repository root.

   ```bash
   cd backend
   python -m venv .venv
   ```

   Activate it:

   ```bash
   # macOS/Linux
   source .venv/bin/activate

   # PowerShell
   .venv\Scripts\Activate.ps1
   ```

2. Create `backend/.env` using the variable names in the root [`.env.example`](.env.example). For a SQLite-backed local run, provide at least a development-only `SECRET_KEY`, `DEBUG=True`, `ALLOWED_HOSTS=localhost,127.0.0.1`, `CORS_ALLOWED_ORIGINS=http://localhost:5173`, and `FRONTEND_URL=http://localhost:5173`; do not add `DATABASE_URL`, `DB_ENGINE`, or `POSTGRES_*` variables. Do not reuse a production secret.

3. Install dependencies, migrate, and start Django.

   ```bash
   pip install -r requirements.txt
   python manage.py migrate
   python manage.py runserver
   ```

4. In a second terminal opened at the repository root, install and start the frontend.

   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

   Vite serves the app at the address it prints (normally `http://localhost:5173`) and proxies `/api` to `http://127.0.0.1:8000` in development. When the frontend must call a separate API directly, set `VITE_API_BASE_URL` in an uncommitted frontend environment file, for example `http://localhost:8000/api`.

## Environment configuration

Use [`.env.example`](.env.example) as the starting point for backend and Docker Compose local variable names. It contains placeholders only—never commit `.env`, `backend/.env`, OAuth client secrets, database URLs with credentials, or mail-provider keys.

| Group | Variables | Purpose |
| --- | --- | --- |
| Django | `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS` | Core Django signing, debug, and host settings. |
| CORS/security | `CORS_ALLOWED_ORIGINS`, `CSRF_TRUSTED_ORIGINS`, `SECURE_SSL_REDIRECT`, cookie and HSTS settings | Browser-origin and HTTPS security configuration. |
| Database | `DATABASE_URL` or `DB_ENGINE`, `DATABASE_*`, `POSTGRES_*` | Choose a URL-based database or PostgreSQL connection settings. |
| OAuth | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI`, `GITHUB_CLIENT_ID`, `GITHUB_CLIENT_SECRET` | Optional social sign-in configuration. |
| Email | `EMAIL_*`, `DEFAULT_FROM_EMAIL`, `BREVO_*` | Invitation delivery through SMTP or the Brevo API. |
| Frontend | `FRONTEND_URL`, optional `VITE_API_BASE_URL` | Public frontend URL and the frontend API base URL. |

Production-oriented values are also documented in [`backend/.env.example`](backend/.env.example) and [`backend/.env.render.example`](backend/.env.render.example). They are templates, not credentials.

## API overview

The API base path is `/api`. Django REST Framework defaults to JWT authentication. The public application routes are the health check; account registration, login, refresh, logout, and OAuth routes; and invitation preview. Project, task, allocation, analytics, ML, skills, and notification routes require JWT authentication, with additional project-membership and manager checks where implemented. Send `Authorization: Bearer <access-token>` after logging in.

| Area | Representative endpoints | Purpose |
| --- | --- | --- |
| Health | `GET /api/health/` | Reports service and database connectivity. |
| Account | `POST /api/account/register/`, `POST /api/account/login/`, `POST /api/account/refresh/`, `POST /api/account/logout/`; `GET/PATCH /api/account/profile/` | Account lifecycle, JWT refresh, and profile data. |
| OAuth | `GET /api/account/oauth/url/`, `POST /api/account/oauth/login/` | Optional Google/GitHub OAuth handoff and login. |
| Skills | `GET/POST /api/skills/`, `GET/POST /api/skills/user/` | Skill catalog and user skill/proficiency records. |
| Projects | `GET/POST /api/projects/`, `GET/PATCH/DELETE /api/projects/{id}/` | Project management and membership. |
| Invitations | `POST /api/projects/{id}/invite/`, `GET /api/invitations/{token}/`, `POST /api/invitations/{token}/accept/` | Create, view, and accept project invitations. |
| Tasks | `GET/POST /api/tasks/`, `PATCH /api/tasks/{id}/progress/`, `POST /api/tasks/{id}/assign/` | Task lifecycle, progress, and assignment. |
| Allocation | `POST /api/allocation/generate/{project_id}/`, `POST /api/allocation/recommend/{task_id}/` | Generate allocation results and ask for reassignment guidance. |
| Analytics | `GET /api/analytics/project/{id}/`, `/team/{id}/`, `/risk/{id}/` | Project, team, and risk metrics. |
| ML | `POST /api/ml/predict-risk/` | Returns model risk prediction and probabilities for validated task features. |
| Notifications | `GET /api/notifications/`, `PATCH /api/notifications/{id}/read/` | Read and update notifications. |
| Diagnostics | `GET /api/diag/`, `POST /api/diag/send-test-email/` | SMTP/socket and test-email diagnostics. These Django views do not enforce DRF JWT permissions; protect them at the deployment boundary if needed. |

Routes and validation are defined in the Django apps under `backend/`; use those serializers and views as the implementation reference when integrating.

## Key workflows

### Allocate project work

1. A manager creates a project and adds members.
2. Members have skills and proficiency levels recorded; tasks have estimates, priority, difficulty, deadlines, and optional required skills.
3. The manager calls the allocation endpoint or uses the allocation screen.
4. FairSplit scores eligible members using skill match, workload score, and the fairness penalty, then writes assignments and notification records.
5. Assignment changes trigger a risk-prediction update when model assets are available.

### Manage a risk signal

1. The model evaluates a task using estimate, difficulty, priority, required skills, skill/workload score, active-task count, days remaining, and completion percentage.
2. The API returns a label, confidence, and class probabilities; tasks retain their latest risk value and confidence.
3. For a high-risk assigned task, an authorized project participant can request a reassignment recommendation. The response identifies the best eligible alternative and its score/reasons; it does not automatically reassign the task.

### Invite a collaborator

1. A project manager creates an invitation with a recipient email and optional role, skills, and message.
2. FairSplit records delivery status and sends through configured email infrastructure.
3. The recipient can view the public invitation preview; an authenticated recipient accepts it and can complete onboarding.

## Development checks

Run checks from the repository root unless noted otherwise.

```bash
# Backend Django checks and tests
cd backend
python manage.py check
python manage.py test

# Frontend lint and production build
cd ../frontend
npm run lint
npm run build

# Return to the repository root for Compose validation
cd ..
docker compose config
```

The `Makefile` also provides `make format`, `make lint`, and `make check` for the backend formatting/linting toolchain. GitHub Actions runs backend checks/tests, frontend build/lint, Docker Compose validation/build, and dependency/security scans; see [`.github/workflows`](.github/workflows).

## Deployment and operations documentation

- [Deployment guide](docs/DEPLOYMENT_GUIDE.md)
- [Architecture notes](docs/architecture/ARCHITECTURE.md)
- [OAuth setup](docs/OAUTH_SETUP.md)
- [Testing runbook](docs/testing/TESTING_RUNBOOK.md)
- [Security and bootstrap specification](docs/security/SECURITY_AND_BOOTSTRAP_SPEC.md)
- [Nagios and Ansible remediation](docs/monitoring/NAGIOS_AND_ANSIBLE_REMEDIATION.md)

`render.yaml`, `railway.json`, and `vercel.json` provide deployment configuration present in this repository. Configure all deployment secrets in the target platform; do not place them in the repository.

## Contributing

Contributions are welcome. Please keep changes focused and consistent with the code and CI checks.

1. Fork the repository and clone your fork.
2. Create a descriptive branch from `main`.

   ```bash
   git switch -c feature/short-description
   ```

3. Make the change and add or update tests when behavior changes.
4. Run the relevant checks from [Development checks](#development-checks).
5. Commit clear, focused changes.

   ```bash
   git add <files>
   git commit -m "Describe the change"
   ```

6. Push your branch and open a pull request against `main`. Explain the problem, implementation, validation performed, and any configuration or deployment impact.

Do not commit secrets, generated local environments, databases, or build output. Review [`.gitignore`](.gitignore) and use environment templates for configuration.

## License

FairSplit is licensed under the [MIT License](LICENSE). Copyright © 2026 Prakhar Purwar.

## Acknowledgements

FairSplit is built with open-source projects including Django, Django REST Framework, React, Vite, PostgreSQL, scikit-learn, Docker, Nginx, Terraform, Ansible, Puppet, and Nagios. Their license notices remain applicable to their respective distributions.

## Contact

- Maintainer: [Prakhar Purwar](https://github.com/PrakharPurwar12)
- Repository: [PrakharPurwar12/FairSplit](https://github.com/PrakharPurwar12/FairSplit)
- Support and bug reports: [GitHub Issues](https://github.com/PrakharPurwar12/FairSplit/issues)
