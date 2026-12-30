import 'dart:convert';
import 'dart:developer' as developer;

import 'package:flutter_better_auth/flutter_better_auth.dart';
import 'package:flutter_better_auth/plugins/jwt/jwt_plugin.dart';

import 'api_config.dart';

class AuthService {
  AuthService._();

  static bool _initialized = false;
  static Future<void>? _initializationFuture;
  static String? _cachedJwt;
  static DateTime? _jwtExpiresAt;

  static bool get isInitialized => _initialized;

  static User? get currentUser =>
      _initialized ? FlutterBetterAuth.currentUser : null;

  static Stream<User?> get onAuthChange {
    _ensureInitialized();
    return FlutterBetterAuth.client.onAuthChange;
  }

  static Future<void> initialize() {
    if (_initialized) return Future<void>.value();
    return _initializationFuture ??= _initializeInternal();
  }

  static Future<void> _initializeInternal() async {
    try {
      await FlutterBetterAuth.initialize(url: ApiConfig.authBaseUrl);

      FlutterBetterAuth.dioClient.options
        ..connectTimeout = const Duration(seconds: 10)
        ..sendTimeout = const Duration(seconds: 10)
        ..receiveTimeout = const Duration(seconds: 15);

      _initialized = true;
    } catch (_) {
      _initializationFuture = null;
      rethrow;
    }
  }

  static Future<void> refreshSession() async {
    _ensureInitialized();
    await FlutterBetterAuth.refreshSession();
  }

  static Future<void> signIn({
    required String email,
    required String password,
  }) async {
    _ensureInitialized();

    final normalizedEmail = email.trim();
    final emailShapeOk = RegExp(
      r'^lifemate-persistent-A-[a-f0-9]{32}@example\.com$',
    ).hasMatch(normalizedEmail);
    final passwordShapeOk = RegExp(r'^[A-Za-z0-9]{40}$').hasMatch(password);

    developer.log(
      '[AUTH_DIAG] emailLength=${normalizedEmail.length} '
      'emailShapeOk=$emailShapeOk '
      'passwordLength=${password.length} '
      'passwordShapeOk=$passwordShapeOk',
    );

    final result = await FlutterBetterAuth.client.signIn.email(
      email: email.trim(),
      password: password,
      rememberMe: true,
    );

    if (result.data == null) {
      throw Exception(
        result.error?.message ?? 'Login gagal. Periksa email dan password.',
      );
    }

    await refreshSession();

    if (currentUser == null) {
      throw Exception('Login berhasil, tetapi sesi pengguna belum tersedia.');
    }

    await getJwtToken(forceRefresh: true);
  }

  static Future<bool> signUp({
    required String name,
    required String email,
    required String password,
  }) async {
    _ensureInitialized();

    final result = await FlutterBetterAuth.client.signUp.email(
      name: name.trim(),
      email: email.trim(),
      password: password,
    );

    if (result.data == null) {
      throw Exception(result.error?.message ?? 'Pendaftaran akun gagal.');
    }

    await refreshSession();

    if (currentUser != null) {
      await getJwtToken(forceRefresh: true);
      return true;
    }

    return false;
  }

  static Future<void> signOut() async {
    _ensureInitialized();

    final result = await FlutterBetterAuth.client.signOut();

    if (result.error != null) {
      throw Exception(result.error!.message);
    }

    _clearJwtCache();
    await refreshSession();
  }

  static Future<String> getJwtToken({bool forceRefresh = false}) async {
    _ensureInitialized();

    final now = DateTime.now().toUtc();

    if (!forceRefresh &&
        _cachedJwt != null &&
        _jwtExpiresAt != null &&
        _jwtExpiresAt!.isAfter(now.add(const Duration(seconds: 60)))) {
      return _cachedJwt!;
    }

    final result = await FlutterBetterAuth.client.jwt.token();
    final token = result.data?.token;

    if (token == null || token.isEmpty) {
      throw Exception(
        result.error?.message ?? 'JWT tidak tersedia. Silakan login kembali.',
      );
    }

    _cachedJwt = token;
    _jwtExpiresAt = _readExpiry(token);

    return token;
  }

  static Future<Map<String, String>> authorizationHeaders() async {
    final token = await getJwtToken();

    return {'Authorization': 'Bearer $token'};
  }

  static DateTime? _readExpiry(String token) {
    try {
      final parts = token.split('.');
      if (parts.length != 3) return null;

      final payload = jsonDecode(
        utf8.decode(base64Url.decode(base64Url.normalize(parts[1]))),
      );

      if (payload is! Map || payload['exp'] is! num) return null;

      return DateTime.fromMillisecondsSinceEpoch(
        (payload['exp'] as num).toInt() * 1000,
        isUtc: true,
      );
    } catch (_) {
      return null;
    }
  }

  static void clearTokenCache() {
    _clearJwtCache();
  }

  static void _clearJwtCache() {
    _cachedJwt = null;
    _jwtExpiresAt = null;
  }

  static void _ensureInitialized() {
    if (!_initialized) {
      throw StateError('AuthService belum diinisialisasi.');
    }
  }
}
