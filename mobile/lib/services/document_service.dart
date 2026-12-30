import 'dart:async';
import 'dart:convert';

import 'package:file_picker/file_picker.dart';
import 'package:http/http.dart' as http;

import 'api_config.dart';
import 'auth_service.dart';

class DocumentService {
  DocumentService({http.Client? client}) : _client = client ?? http.Client();

  final http.Client _client;

  static const int maxFileSize = 10 * 1024 * 1024;

  static const Map<String, String> mimeTypes = {
    'pdf': 'application/pdf',
    'docx':
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'txt': 'text/plain',
    'csv': 'text/csv',
  };

  Uri _uri(String path) => Uri.parse('${ApiConfig.baseUrl}$path');

  Map<String, dynamic> _decode(http.Response response) {
    final body = utf8.decode(response.bodyBytes, allowMalformed: true);

    final decoded = jsonDecode(body);
    if (decoded is Map<String, dynamic>) return decoded;

    throw const FormatException('Format respons dokumen tidak valid.');
  }

  void _ensureSuccess(http.Response response, Map<String, dynamic> data) {
    if (response.statusCode < 200 || response.statusCode >= 300) {
      final detail = data['detail'] ?? data['message'] ?? 'Permintaan gagal';
      throw Exception('$detail (HTTP ${response.statusCode})');
    }
  }

  Future<Map<String, dynamic>> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Duration timeout = const Duration(seconds: 45),
  }) async {
    final uri = _uri(path);
    final headers = <String, String>{
      'Accept': 'application/json',
      if (method == 'POST') 'Content-Type': 'application/json',
      ...await AuthService.authorizationHeaders(),
    };
    late http.Response response;

    try {
      switch (method) {
        case 'GET':
          response = await _client.get(uri, headers: headers).timeout(timeout);
        case 'POST':
          response = await _client
              .post(uri, headers: headers, body: jsonEncode(body ?? {}))
              .timeout(timeout);
        case 'DELETE':
          response = await _client
              .delete(uri, headers: headers)
              .timeout(timeout);
        default:
          throw UnsupportedError('HTTP method tidak didukung: $method');
      }
    } on TimeoutException {
      throw Exception('Waktu tunggu server habis. Coba lagi.');
    }

    final data = _decode(response);
    _ensureSuccess(response, data);
    return data;
  }

  Future<List<Map<String, dynamic>>> getDocuments({
    int limit = 50,
    int offset = 0,
  }) async {
    final data = await _request(
      'GET',
      '/documents?limit=$limit&offset=$offset',
    );

    final items = data['documents'];
    if (items is! List) {
      throw const FormatException('Format daftar dokumen tidak valid.');
    }

    return items.map((item) {
      if (item is Map) return Map<String, dynamic>.from(item);
      throw const FormatException('Data dokumen tidak valid.');
    }).toList();
  }

  Future<Map<String, dynamic>> getDocument(String id) async {
    final encodedId = Uri.encodeComponent(id);
    final data = await _request('GET', '/documents/$encodedId');
    final document = data['document'];

    if (document is! Map) {
      throw const FormatException('Detail dokumen tidak valid.');
    }

    return {
      'document': Map<String, dynamic>.from(document),
      'tasks': (data['tasks'] as List? ?? [])
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList(),
    };
  }

  Future<Map<String, dynamic>> uploadDocument(
    PlatformFile file, {
    String category = 'study',
  }) async {
    final bytes = await file.readAsBytes();

    if (bytes.length > maxFileSize) {
      throw Exception('Ukuran file maksimal 10 MB.');
    }

    final extension = (file.extension ?? '').toLowerCase();
    final mimeType = mimeTypes[extension];
    if (mimeType == null) {
      throw Exception('Format yang didukung: PDF, DOCX, TXT, dan CSV.');
    }

    final safeName = file.name.replaceAll(RegExp(r'[\r\n]'), '_');

    http.Response response;
    try {
      response = await _client
          .post(
            _uri('/documents/upload'),
            headers: {
              'Content-Type': mimeType,
              'Accept': 'application/json',
              'x-file-name': safeName,
              'x-document-category': category,
              ...await AuthService.authorizationHeaders(),
            },
            body: bytes,
          )
          .timeout(const Duration(seconds: 60));
    } on TimeoutException {
      throw Exception('Upload timeout. Periksa koneksi lalu coba lagi.');
    }

    final data = _decode(response);
    _ensureSuccess(response, data);

    final document = data['document'];
    if (document is! Map) {
      throw const FormatException('Respons upload tidak valid.');
    }

    return Map<String, dynamic>.from(document);
  }

  Future<Map<String, dynamic>> processDocument(String id) async {
    final encodedId = Uri.encodeComponent(id);
    return _request(
      'POST',
      '/documents/$encodedId/process',
      timeout: const Duration(seconds: 120),
    );
  }

  Future<Uri?> downloadAndSaveDocument({
    required String documentId,
    required String fileName,
    required String mimeType,
  }) async {
    final encodedId = Uri.encodeComponent(documentId);
    final uri = _uri('/documents/$encodedId/download');
    final headers = <String, String>{
      'Accept': mimeType,
      ...await AuthService.authorizationHeaders(),
    };

    late http.Response response;
    try {
      response = await _client
          .get(uri, headers: headers)
          .timeout(const Duration(seconds: 120));
    } on TimeoutException {
      throw Exception('Download dokumen timeout. Coba lagi.');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      var detail = 'Download gagal';
      try {
        final data = _decode(response);
        detail = (data['detail'] ?? data['message'] ?? detail).toString();
      } catch (_) {
        // Keep the generic error when the server response is not JSON.
      }
      throw Exception('$detail (HTTP ${response.statusCode})');
    }

    return FilePicker.saveFile(
      dialogTitle: 'Simpan dokumen LifeMate',
      fileName: fileName,
      bytes: response.bodyBytes,
      mimeType: mimeType.isEmpty ? 'application/octet-stream' : mimeType,
    );
  }

  Future<void> deleteDocument(String id) async {
    final encodedId = Uri.encodeComponent(id);
    await _request('DELETE', '/documents/$encodedId');
  }

  void dispose() => _client.close();
}
