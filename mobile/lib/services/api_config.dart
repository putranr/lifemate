class ApiConfig {
  ApiConfig._();

  static const String baseUrl = String.fromEnvironment(
    'LIFEMATE_API_BASE_URL',
    defaultValue: 'https://lifemate-api-dev.shelaputranr.workers.dev',
  );

  static const String authBaseUrl = String.fromEnvironment(
    'LIFEMATE_AUTH_BASE_URL',
    defaultValue:
        'https://ep-holy-wildflower-azabaibj.neonauth.c-3.ap-southeast-1.aws.neon.tech/neondb/auth',
  );
}