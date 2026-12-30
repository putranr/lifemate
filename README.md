# LifeMate

LifeMate is a personal AI assistant application designed to help users manage conversations, documents, and personal information through an integrated mobile and cloud backend.

## Architecture

- **Mobile:** Flutter and Dart
- **Backend:** Python 3.13+, FastAPI, Cloudflare Workers Python
- **AI inference:** Cloudflare Workers AI
- **Database:** Neon PostgreSQL through Cloudflare Hyperdrive
- **Object storage:** Cloudflare R2
- **Authentication:** Neon Auth with JWT verification

## Current capabilities

- AI-powered chat interface.
- Authenticated API access.
- Conversation and message retrieval.
- Personal memory management.
- Document upload and document processing.
- PDF, DOCX, TXT, and CSV document support.
- Document classification and information extraction components.
- OCR-related document processing components.

Feature availability depends on the deployed backend configuration and database migrations.

## Repository structure

```text
lifemate/
├── backend/
│   ├── migrations/
│   ├── scripts/
│   ├── src/
│   ├── tests/
│   ├── pyproject.toml
│   └── wrangler.example.jsonc
├── mobile/
│   ├── android/
│   ├── ios/
│   ├── lib/
│   ├── test/
│   └── pubspec.yaml
└── README.md
```

## Requirements

- Python 3.13 or later
- uv
- Node.js and npm
- Flutter SDK
- Cloudflare account for deployment
- Neon PostgreSQL database
- Cloudflare R2 bucket

## Backend setup

Open the backend directory:

```powershell
cd backend
```

Install Python dependencies:

```powershell
uv sync --group dev
```

Create a local Wrangler configuration from the example:

```powershell
Copy-Item wrangler.example.jsonc wrangler.jsonc
```

Edit the local configuration with your own Cloudflare Hyperdrive ID, R2 bucket name, and Neon Auth configuration.

Do not commit the local `wrangler.jsonc` file.

Start the development server:

```powershell
uv run python -m pywrangler dev
```

The Python Workers CLI synchronizes Python dependencies before forwarding development commands to Wrangler.

## Required backend bindings

The Worker expects the following bindings and environment values:

| Name | Purpose |
|---|---|
| `AI` | Cloudflare Workers AI binding |
| `HYPERDRIVE` | PostgreSQL connection through Hyperdrive |
| `DOCUMENTS_BUCKET` | Cloudflare R2 bucket |
| `NEON_AUTH_JWKS_URL` | Neon Auth JWKS endpoint |
| `NEON_AUTH_ISSUER` | Expected JWT issuer |
| `NEON_AUTH_AUDIENCE` | Expected JWT audience |

Use your own infrastructure values. Keep credentials and private configuration out of source control.

## Database

Database migration files are located in `backend/migrations/`.

Review the migration files and apply the required migrations to your own PostgreSQL database before using features that depend on those tables.

Never run migrations against a production database without reviewing the SQL and preparing a backup.

## Mobile setup

Open the mobile directory:

```powershell
cd mobile
flutter pub get
```

Run the application:

```powershell
flutter run
```

The API endpoints can be overridden at build or run time:

```powershell
flutter run --dart-define=LIFEMATE_API_BASE_URL=https://your-api.example.com --dart-define=LIFEMATE_AUTH_BASE_URL=https://your-auth.example.com
```

The application also contains default endpoint values in its API configuration. Replace or override them when connecting to your own deployment.

## Testing

Backend tests:

```powershell
cd backend
uv run --no-sync python -m unittest discover -s tests -v
```

Flutter tests:

```powershell
cd mobile
flutter test
```

Flutter static analysis:

```powershell
flutter analyze
```

## Project status

LifeMate is an evolving software project. Some components may require additional deployment configuration, database setup, or integration testing.

Local automated test results do not necessarily represent production deployment validation.

## Security

- Do not commit `.env` files, access tokens, private keys, or credentials.
- Use your own Cloudflare and Neon resources.
- Keep local Wrangler configuration files private.
- Review uploaded document handling and access-control configuration before deployment.

## License

No license has been specified yet. All rights are reserved unless a license is added to this repository.
