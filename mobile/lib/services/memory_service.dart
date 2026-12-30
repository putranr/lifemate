import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:lifemate/services/api_config.dart';
import 'package:lifemate/services/auth_service.dart';

class MemoryService {
  MemoryService({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  static String get baseUrl => ApiConfig.baseUrl;

  Future<List<Map<String, dynamic>>> getMemories() async {
    final data = await _request('GET', '/memories');
    final items = data['memories'];

    if (items is! List) {
      throw const FormatException('Format daftar memory tidak valid.');
    }

    return items.map((item) {
      if (item is Map) {
        return Map<String, dynamic>.from(item);
      }

      throw const FormatException('Data memory tidak valid.');
    }).toList();
  }

  Future<Map<String, dynamic>> createMemory({
    required String category,
    required String content,
    double confidence = 1.0,
  }) {
    return _request(
      'POST',
      '/memories',
      body: {
        'category': category,
        'content': content,
        'confidence': confidence,
      },
    );
  }

  Future<Map<String, dynamic>> updateMemory({
    required String id,
    required String category,
    required String content,
    double confidence = 1.0,
  }) {
    final encodedId = Uri.encodeComponent(id);

    return _request(
      'PATCH',
      '/memories/$encodedId',
      body: {
        'category': category,
        'content': content,
        'confidence': confidence,
      },
    );
  }

  Future<List<Map<String, dynamic>>> getMemorySuggestions({
    String? status,
    int limit = 50,
  }) async {
    var path = '/memory-suggestions?limit=$limit';

    if (status != null) {
      path += '&status=${Uri.encodeQueryComponent(status)}';
    }

    final data = await _request('GET', path);
    final items = data['suggestions'];

    if (items is! List) {
      throw const FormatException('Format riwayat saran memory tidak valid.');
    }

    return items.map((item) {
      if (item is Map) {
        return Map<String, dynamic>.from(item);
      }

      throw const FormatException('Data saran memory tidak valid.');
    }).toList();
  }

  Future<Map<String, dynamic>> approveSuggestion(String id) {
    final encodedId = Uri.encodeComponent(id);

    return _request('POST', '/memory-suggestions/$encodedId/approve');
  }

  Future<Map<String, dynamic>> rejectSuggestion(String id) {
    final encodedId = Uri.encodeComponent(id);

    return _request('POST', '/memory-suggestions/$encodedId/reject');
  }

  Future<Map<String, dynamic>> deleteMemory(String id) {
    final encodedId = Uri.encodeComponent(id);

    return _request('DELETE', '/memories/$encodedId');
  }

  Future<Map<String, dynamic>> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
  }) async {
    final uri = Uri.parse('$baseUrl$path');

    final headers = <String, String>{
      'Content-Type': 'application/json; charset=utf-8',
      'Accept': 'application/json',
      ...await AuthService.authorizationHeaders(),
    };

    try {
      late http.Response response;

      if (method == 'GET') {
        response = await _client
            .get(uri, headers: headers)
            .timeout(const Duration(seconds: 45));
      } else if (method == 'POST') {
        if (body == null) {
          response = await _client
              .post(uri, headers: headers)
              .timeout(const Duration(seconds: 45));
        } else {
          response = await _client
              .post(uri, headers: headers, body: jsonEncode(body))
              .timeout(const Duration(seconds: 45));
        }
      } else if (method == 'PATCH') {
        response = await _client
            .patch(uri, headers: headers, body: jsonEncode(body))
            .timeout(const Duration(seconds: 45));
      } else if (method == 'DELETE') {
        response = await _client
            .delete(uri, headers: headers)
            .timeout(const Duration(seconds: 45));
      } else {
        throw UnsupportedError('HTTP method tidak didukung.');
      }

      final responseText = utf8.decode(
        response.bodyBytes,
        allowMalformed: true,
      );

      final decoded = responseText.isEmpty
          ? <String, dynamic>{}
          : jsonDecode(responseText);

      final data = decoded is Map<String, dynamic>
          ? decoded
          : <String, dynamic>{};

      if (response.statusCode < 200 || response.statusCode >= 300) {
        throw Exception(
          '${data['detail'] ?? 'Permintaan memory gagal'} '
          '(HTTP ${response.statusCode})',
        );
      }

      return data;
    } on TimeoutException {
      throw Exception('Waktu tunggu database habis. Coba lagi.');
    }
  }

  void dispose() {
    _client.close();
  }
}
