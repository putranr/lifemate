# LifeMate Mobile

Flutter mobile application for LifeMate, a personal AI assistant.

## Requirements

- Flutter SDK
- Dart SDK compatible with the Flutter project
- Android Studio or another supported Flutter development environment

## Setup

Install dependencies:

```powershell
flutter pub get
```

Run the application:

```powershell
flutter run
```

## API configuration

The mobile application supports these compile-time configuration values:

- `LIFEMATE_API_BASE_URL`
- `LIFEMATE_AUTH_BASE_URL`

Example:

```powershell
flutter run --dart-define=LIFEMATE_API_BASE_URL=https://your-api.example.com --dart-define=LIFEMATE_AUTH_BASE_URL=https://your-auth.example.com
```

See `lib/services/api_config.dart` for the default endpoint configuration.

## Validation

Run Flutter tests:

```powershell
flutter test
```

Run static analysis:

```powershell
flutter analyze
```

## Project structure

- `lib/`: application source code
- `lib/services/`: API, authentication, document, and memory services
- `lib/widgets/`: reusable UI components
- `test/`: Flutter tests
- `android/`: Android platform project
- `ios/`: iOS platform project
- `web/`: web platform project

The mobile application requires a compatible LifeMate backend and authentication service.
