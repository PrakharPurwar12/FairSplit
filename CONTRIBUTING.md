# Contributing to FairSplit

Thank you for considering a contribution. Focused changes that include appropriate validation and clear documentation are welcome.

## Before you start

- Check the existing [issues](https://github.com/PrakharPurwar12/FairSplit/issues) and pull requests to avoid duplicating work.
- For a substantial change, open an issue first to discuss the approach.
- Never include credentials, production data, local databases, generated build output, or private user information.

## Branches and commits

Create a descriptive branch from `main`. Use a prefix that matches the work:

- `feature/short-description`
- `fix/short-description`
- `docs/short-description`
- `chore/short-description`
- `security/short-description`

Use a concise Conventional Commit message, for example `fix(allocation): handle empty project teams`. Common types include `feat`, `fix`, `docs`, `test`, `refactor`, `chore`, `ci`, and `security`.

## Coding standards

- Keep changes focused and preserve existing application and deployment behavior.
- Backend Python formatting and import order use Black and isort with the settings in `pyproject.toml`; linting uses the repository's flake8 configuration.
- Frontend code uses the existing ESLint configuration. Follow the established React and JavaScript patterns.
- Add or update tests when changing behavior. Do not commit generated files or credentials.
- Update documentation when a change affects setup, configuration, or contributor workflows.

## Run checks

Run the relevant checks before opening a pull request. From the repository root:

```bash
cd backend
python manage.py check
python manage.py test
cd ../frontend
npm ci
npm run lint
npm run build
cd ..
docker compose config
```

When Docker is available, also validate the image build:

```bash
docker compose build
```

`make check` runs the backend formatting and lint checks when the required tools are installed. GitHub Actions also runs the backend checks and tests, frontend lint/build, Docker validation/build, and security scans.

## Pull requests

- Open pull requests against `main` and use the repository pull request template.
- Explain the problem, the approach, and any behavior or configuration impact.
- List the checks you ran and their results; identify checks you could not run.
- Include screenshots for user-facing changes when they help reviewers.
- Link relevant issues. Do not create placeholder issues solely to attach a pull request.
- Keep each pull request reviewable and do not bundle unrelated changes.
