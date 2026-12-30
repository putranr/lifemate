import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:lifemate/services/api_config.dart';
import 'package:lifemate/services/auth_service.dart';

class ApiService {
  ApiService({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  static String get baseUrl => ApiConfig.baseUrl;

  Future<Map<String, dynamic>> getHealth() {
    return _get('/health', authenticated: false);
  }

  Future<Map<String, dynamic>> getRoot() {
    return _get('/', authenticated: false);
  }

  // Mengambil semua daftar percakapan.
  Future<List<Map<String, dynamic>>> getConversations() async {
    final data = await _get('/conversations');
    final items = data['conversations'];

    if (items is! List) {
      throw const FormatException('Format daftar percakapan tidak valid.');
    }

    return items.map((item) {
      if (item is Map) {
        return Map<String, dynamic>.from(item);
      }

      throw const FormatException('Data percakapan tidak valid.');
    }).toList();
  }

  // Mengambil seluruh pesan berdasarkan Conversation ID.
  Future<List<Map<String, dynamic>>> getConversationMessages(
    String conversationId,
  ) async {
    final encodedId = Uri.encodeComponent(conversationId);

    final data = await _get('/conversations/$encodedId/messages');

    final items = data['messages'];

    if (items is! List) {
      throw const FormatException('Format pesan percakapan tidak valid.');
    }

    return items.map((item) {
      if (item is Map) {
        return Map<String, dynamic>.from(item);
      }

      throw const FormatException('Data pesan tidak valid.');
    }).toList();
  }

  Future<Map<String, dynamic>> sendChat(
    String message, {
    String? conversationId,
    List<Map<String, String>> history = const [],
    List<String> documentIds = const [],
  }) async {
    final uri = Uri.parse('$baseUrl/chat');

    try {
      final response = await _client
          .post(
            uri,
            headers: {
              'Content-Type': 'application/json; charset=utf-8',
              'Accept': 'application/json',
              ...await AuthService.authorizationHeaders(),
            },
            body: jsonEncode({
              'message': message,
              'conversation_id': conversationId,
              'history': history,
              'document_ids': documentIds,
            }),
          )
          .timeout(const Duration(seconds: 60));

      final data = _decodeResponse(response);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw Exception(
          '${data['detail'] ?? 'Gagal menghubungi AI'} '
          '(HTTP ${response.statusCode})',
        );
      }

      final reply = data['reply'];

      if (reply is! String || reply.trim().isEmpty) {
        throw Exception('AI memberikan jawaban kosong.');
      }

      return data;
    } on TimeoutException {
      throw Exception('Waktu tunggu AI habis. Silakan coba lagi.');
    }
  }

  Future<Map<String, dynamic>> _get(
    String path, {
    bool authenticated = true,
  }) async {
    final uri = Uri.parse('$baseUrl$path');
    final headers = <String, String>{
      'Accept': 'application/json',
      if (authenticated) ...await AuthService.authorizationHeaders(),
    };

    try {
      final response = await _client
          .get(uri, headers: headers)
          .timeout(const Duration(seconds: 45));

      final data = _decodeResponse(response);

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw Exception(
          '${data['detail'] ?? 'Permintaan gagal'} '
          '(HTTP ${response.statusCode})',
        );
      }

      return data;
    } on TimeoutException {
      throw Exception('Koneksi backend timeout.');
    }
  }

  Map<String, dynamic> _decodeResponse(http.Response response) {
    final body = utf8.decode(response.bodyBytes, allowMalformed: true);

    final decoded = jsonDecode(body);

    if (decoded is Map<String, dynamic>) {
      return decoded;
    }

    throw const FormatException('Format respons backend tidak valid.');
  }

  void dispose() {
    _client.close();
  }
}
