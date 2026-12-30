import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:lifemate/services/document_service.dart';

class DocumentPage extends StatefulWidget {
  final bool selectionMode;

  const DocumentPage({super.key, this.selectionMode = false});

  @override
  State<DocumentPage> createState() => _DocumentPageState();
}

class _DocumentPageState extends State<DocumentPage> {
  final DocumentService _service = DocumentService();

  List<Map<String, dynamic>> _documents = [];
  final Set<String> _selectedDocumentIds = {};
  bool _loading = true;
  bool _busy = false;
  String _category = 'study';
  String? _error;

  static const Color primary = Color(0xFF326B91);

  @override
  void initState() {
    super.initState();
    _loadDocuments();
  }

  @override
  void dispose() {
    _service.dispose();
    super.dispose();
  }

  Future<void> _loadDocuments() async {
    setState(() {
      _loading = true;
      _error = null;
    });

    try {
      final documents = await _service.getDocuments();
      if (!mounted) return;
      setState(() {
        _documents = documents;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
  }

  void _message(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(message)));
  }

  Future<void> _uploadDocument() async {
    if (_busy) return;

    try {
      final result = await FilePicker.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['pdf', 'docx', 'txt', 'csv'],
      );

      if (result.isEmpty || !mounted) return;

      final file = result.single;

      setState(() => _busy = true);
      _message('Mengunggah ${file.name}...');

      final document = await _service.uploadDocument(file, category: _category);

      if (!mounted) return;

      final id = document['id']?.toString();
      if (id == null || id.isEmpty) {
        throw Exception('ID dokumen tidak ditemukan dari server.');
      }

      _message('Upload berhasil. AI sedang memproses dokumen...');

      try {
        await _service.processDocument(id);
        _message('Dokumen berhasil diproses AI.');
      } catch (e) {
        _message('Upload berhasil, tetapi pemrosesan gagal: $e');
      }

      await _loadDocuments();
    } catch (e) {
      _message('Gagal mengunggah dokumen: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _processAgain(String id) async {
    if (_busy) return;

    setState(() => _busy = true);
    try {
      await _service.processDocument(id);
      _message('Pemrosesan dokumen berhasil.');
      await _loadDocuments();
    } catch (e) {
      _message('Pemrosesan gagal: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteDocument(Map<String, dynamic> document) async {
    final id = document['id']?.toString();
    if (id == null || _busy) return;

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Hapus dokumen?'),
        content: Text(
          'Dokumen "${document['original_filename'] ?? 'Tanpa nama'}" '
          'akan dihapus permanen.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Batal'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            style: FilledButton.styleFrom(backgroundColor: Colors.red),
            child: const Text('Hapus'),
          ),
        ],
      ),
    );

    if (confirmed != true || !mounted) return;

    setState(() => _busy = true);
    try {
      await _service.deleteDocument(id);
      _message('Dokumen berhasil dihapus.');
      await _loadDocuments();
    } catch (e) {
      _message('Gagal menghapus dokumen: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _showDetails(Map<String, dynamic> item) async {
    final id = item['id']?.toString();
    if (id == null) return;

    showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => const AlertDialog(
        content: Row(
          children: [
            CircularProgressIndicator(),
            SizedBox(width: 18),
            Expanded(child: Text('Memuat detail dokumen...')),
          ],
        ),
      ),
    );

    try {
      final result = await _service.getDocument(id);
      if (!mounted) return;

      Navigator.of(context, rootNavigator: true).pop();

      final document = result['document'] as Map<String, dynamic>;
      final tasks = result['tasks'] as List<Map<String, dynamic>>;

      final rawExtractionData = document['extraction_data'];
      final extractionData = rawExtractionData is Map
          ? Map<String, dynamic>.from(rawExtractionData)
          : <String, dynamic>{};
      final rawClassification = extractionData['academic_classification'];
      final academicClassification = rawClassification is Map
          ? Map<String, dynamic>.from(rawClassification)
          : null;

      await showModalBottomSheet<void>(
        context: context,
        isScrollControlled: true,
        showDragHandle: true,
        builder: (context) => SafeArea(
          child: DraggableScrollableSheet(
            expand: false,
            initialChildSize: 0.8,
            maxChildSize: 0.95,
            builder: (context, controller) => ListView(
              controller: controller,
              padding: const EdgeInsets.all(20),
              children: [
                Text(
                  document['original_filename']?.toString() ?? 'Dokumen',
                  style: const TextStyle(
                    fontSize: 19,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                const SizedBox(height: 12),
                _buildAcademicClassificationCard(academicClassification),
                const SizedBox(height: 16),
                const Text(
                  'Ringkasan AI',
                  style: TextStyle(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 6),
                Text(
                  document['summary']?.toString().isNotEmpty == true
                      ? document['summary'].toString()
                      : 'Belum ada ringkasan.',
                ),
                const SizedBox(height: 20),
                const Text(
                  'Tugas terdeteksi',
                  style: TextStyle(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 8),
                if (tasks.isEmpty)
                  const Text('Belum ada tugas yang terdeteksi.')
                else
                  ...tasks.map(
                    (task) => Card(
                      child: ListTile(
                        title: Text(task['title']?.toString() ?? '-'),
                        subtitle: Text(
                          [
                            if (task['subject'] != null)
                              task['subject'].toString(),
                            if (task['deadline_text'] != null)
                              'Tenggat: ${task['deadline_text']}',
                          ].join(' Ã¢â‚¬Â¢ '),
                        ),
                      ),
                    ),
                  ),
                const SizedBox(height: 20),
                const Text(
                  'Teks hasil ekstraksi',
                  style: TextStyle(fontWeight: FontWeight.bold),
                ),
                const SizedBox(height: 8),
                SelectableText(
                  document['extracted_text']?.toString().isNotEmpty == true
                      ? document['extracted_text'].toString()
                      : 'Belum ada teks hasil ekstraksi.',
                ),
                const SizedBox(height: 30),
              ],
            ),
          ),
        ),
      );
    } catch (e) {
      if (!mounted) return;
      Navigator.of(context, rootNavigator: true).pop();
      _message('Gagal memuat detail: $e');
    }
  }


  Widget _buildAcademicClassificationCard(
    Map<String, dynamic>? classification,
  ) {
    final code = classification?['category_code']?.toString();
    final label = classification?['category_label']?.toString();
    final status = classification?['status']?.toString();
    final rationale = classification?['rationale']?.toString();
    final confidenceValue = classification?['confidence'];
    final confidence = confidenceValue is num
        ? confidenceValue.toDouble()
        : double.tryParse(confidenceValue?.toString() ?? '');
    final evidenceValue = classification?['evidence'];
    final evidence = evidenceValue is List
        ? evidenceValue
            .map((item) => item.toString().trim())
            .where((item) => item.isNotEmpty)
            .toList()
        : <String>[];

    final isClassified =
        status == 'classified' && code != null && code.isNotEmpty;

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Icon(Icons.school_rounded),
                const SizedBox(width: 8),
                const Expanded(
                  child: Text(
                    'Klasifikasi Akademik',
                    style: TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
                if (isClassified)
                  Chip(
                    label: Text(code),
                    visualDensity: VisualDensity.compact,
                  )
                else
                  const Chip(
                    label: Text('Perlu ditinjau'),
                    visualDensity: VisualDensity.compact,
                  ),
              ],
            ),
            const SizedBox(height: 8),
            Text(
              isClassified
                  ? (label?.isNotEmpty == true
                      ? label!
                      : 'Kategori $code')
                  : status == 'needs_review'
                      ? 'Dokumen belum dapat diklasifikasikan dengan yakin.'
                      : 'Belum ada hasil klasifikasi akademik.',
              style: const TextStyle(fontSize: 14),
            ),
            if (confidence != null) ...[
              const SizedBox(height: 12),
              Text(
                'Confidence model: ${(confidence * 100).round()}%',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            ],
            if (rationale?.isNotEmpty == true) ...[
              const SizedBox(height: 12),
              const Text(
                'Alasan klasifikasi',
                style: TextStyle(fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 4),
              Text(rationale!),
            ],
            if (evidence.isNotEmpty) ...[
              const SizedBox(height: 12),
              const Text(
                'Bukti dari dokumen',
                style: TextStyle(fontWeight: FontWeight.w600),
              ),
              const SizedBox(height: 4),
              ...evidence.map(
                (item) => Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text('?$item?'),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  IconData _fileIcon(String? name) {
    final extension = name?.split('.').last.toLowerCase();
    switch (extension) {
      case 'pdf':
        return Icons.picture_as_pdf_rounded;
      case 'docx':
        return Icons.description_rounded;
      case 'txt':
        return Icons.text_snippet_rounded;
      default:
        return Icons.insert_drive_file_rounded;
    }
  }

  Color _statusColor(String? status) {
    switch (status) {
      case 'ready':
        return Colors.green;
      case 'failed':
        return Colors.red;
      case 'processing':
        return Colors.orange;
      default:
        return Colors.blueGrey;
    }
  }

  String _formatSize(dynamic size) {
    final bytes = int.tryParse(size?.toString() ?? '') ?? 0;
    if (bytes >= 1024 * 1024) {
      return '${(bytes / (1024 * 1024)).toStringAsFixed(1)} MB';
    }
    return '${(bytes / 1024).toStringAsFixed(1)} KB';
  }

  void _toggleDocumentSelection(Map<String, dynamic> document) {
    final id = document['id']?.toString() ?? '';
    final status = document['processing_status']?.toString() ?? '';

    if (id.isEmpty || status != 'ready') return;

    setState(() {
      if (_selectedDocumentIds.contains(id)) {
        _selectedDocumentIds.remove(id);
      } else if (_selectedDocumentIds.length < 5) {
        _selectedDocumentIds.add(id);
      } else {
        _message('Maksimal 5 dokumen dapat dilampirkan.');
      }
    });
  }

  Widget _buildDocument(Map<String, dynamic> document) {
    final name = document['original_filename']?.toString() ?? 'Tanpa nama';
    final status = document['processing_status']?.toString() ?? 'uploaded';
    final id = document['id']?.toString() ?? '';
    final isSelected = _selectedDocumentIds.contains(id);

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
        leading: widget.selectionMode
            ? Checkbox(
                value: isSelected,
                activeColor: primary,
                onChanged: status == 'ready'
                    ? (_) => _toggleDocumentSelection(document)
                    : null,
              )
            : Icon(_fileIcon(name), color: primary, size: 32),
        title: Text(
          name,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: const TextStyle(fontWeight: FontWeight.w600),
        ),
        subtitle: Padding(
          padding: const EdgeInsets.only(top: 7),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(_formatSize(document['file_size'])),
              const SizedBox(height: 5),
              Row(
                children: [
                  Icon(Icons.circle, size: 9, color: _statusColor(status)),
                  const SizedBox(width: 6),
                  Text(
                    status.toUpperCase(),
                    style: TextStyle(
                      color: _statusColor(status),
                      fontSize: 11,
                      fontWeight: FontWeight.bold,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        trailing: widget.selectionMode
            ? (isSelected
                ? const Icon(Icons.check_circle, color: primary)
                : const Icon(Icons.circle_outlined, color: Colors.black26))
            : PopupMenuButton<String>(
          enabled: !_busy,
          onSelected: (value) {
            if (value == 'detail') _showDetails(document);
            if (value == 'process') _processAgain(id);
            if (value == 'delete') _deleteDocument(document);
          },
          itemBuilder: (context) => [
            const PopupMenuItem(value: 'detail', child: Text('Lihat detail')),
            if (status != 'ready')
              const PopupMenuItem(
                value: 'process',
                child: Text('Proses ulang'),
              ),
            const PopupMenuItem(value: 'delete', child: Text('Hapus')),
          ],
        ),
        onTap: widget.selectionMode
            ? (status == 'ready'
                ? () => _toggleDocumentSelection(document)
                : null)
            : () => _showDetails(document),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final visibleDocuments = widget.selectionMode
        ? _documents.where((document) =>
            document['processing_status']?.toString() == 'ready').toList()
        : _documents;

    return Scaffold(
      appBar: AppBar(
        automaticallyImplyLeading: !widget.selectionMode,
        leading: widget.selectionMode
            ? IconButton(
                tooltip: 'Kembali ke LifeMate',
                icon: const Icon(Icons.arrow_back_rounded),
                onPressed: () => Navigator.of(context).pop(),
              )
            : null,
        title: Text(
          widget.selectionMode ? 'Pilih Dokumen' : 'Document Manager',
          style: const TextStyle(fontWeight: FontWeight.bold),
        ),
        actions: [
          IconButton(
            onPressed: _busy ? null : _loadDocuments,
            icon: const Icon(Icons.refresh_rounded),
            tooltip: 'Muat ulang',
          ),
        ],
      ),
      floatingActionButton: widget.selectionMode
          ? null
          : FloatingActionButton.extended(
              onPressed: _busy ? null : _uploadDocument,
              backgroundColor: primary,
              foregroundColor: Colors.white,
              icon: const Icon(Icons.upload_file_rounded),
              label: const Text('Upload dokumen'),
            ),
      bottomNavigationBar: widget.selectionMode
          ? SafeArea(
              minimum: const EdgeInsets.fromLTRB(16, 8, 16, 12),
              child: FilledButton.icon(
                onPressed: _selectedDocumentIds.isEmpty
                    ? null
                    : () {
                        final selected = _documents.where((document) {
                          return _selectedDocumentIds.contains(
                            document['id']?.toString(),
                          );
                        }).toList();
                        Navigator.pop(context, selected);
                      },
                icon: const Icon(Icons.attach_file_rounded),
                label: Text('Lampirkan (${_selectedDocumentIds.length})'),
                style: FilledButton.styleFrom(
                  backgroundColor: primary,
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 14),
                ),
              ),
            )
          : null,
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                const Text(
                  'Simpan dan pahami dokumenmu dengan bantuan AI.',
                  style: TextStyle(color: Colors.black54),
                ),
                const SizedBox(height: 14),
                DropdownButtonFormField<String>(
                  initialValue: _category,
                  decoration: const InputDecoration(
                    labelText: 'Kategori dokumen',
                    border: OutlineInputBorder(),
                    prefixIcon: Icon(Icons.folder_outlined),
                  ),
                  items: const [
                    DropdownMenuItem(value: 'study', child: Text('Belajar')),
                    DropdownMenuItem(value: 'work', child: Text('Pekerjaan')),
                    DropdownMenuItem(value: 'personal', child: Text('Pribadi')),
                    DropdownMenuItem(value: 'other', child: Text('Lainnya')),
                  ],
                  onChanged: _busy
                      ? null
                      : (value) {
                          if (value != null) {
                            setState(() => _category = value);
                          }
                        },
                ),
              ],
            ),
          ),
          if (_busy) const LinearProgressIndicator(),
          Expanded(
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _error != null
                ? Center(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.cloud_off_rounded, size: 42),
                          const SizedBox(height: 12),
                          Text(_error!, textAlign: TextAlign.center),
                          const SizedBox(height: 12),
                          FilledButton(
                            onPressed: _loadDocuments,
                            child: const Text('Coba lagi'),
                          ),
                        ],
                      ),
                    ),
                  )
                : visibleDocuments.isEmpty
                ? Center(
                    child: Padding(
                      padding: EdgeInsets.all(30),
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(
                            Icons.folder_open_rounded,
                            size: 64,
                            color: Colors.black26,
                          ),
                          SizedBox(height: 14),
                          Text(
                            widget.selectionMode
                              ? 'Belum ada dokumen siap digunakan'
                              : 'Belum ada dokumen',
                            style: TextStyle(
                              fontSize: 17,
                              fontWeight: FontWeight.bold,
                            ),
                          ),
                          SizedBox(height: 6),
                          Text(
                            widget.selectionMode
                              ? 'Dokumen yang sudah selesai diproses akan muncul di sini.'
                              : 'Upload PDF, DOCX, TXT, atau CSV untuk mulai.',
                            textAlign: TextAlign.center,
                            style: TextStyle(color: Colors.black54),
                          ),
                        ],
                      ),
                    ),
                  )
                : RefreshIndicator(
                    onRefresh: _loadDocuments,
                    child: ListView.builder(
                      padding: const EdgeInsets.fromLTRB(16, 4, 16, 90),
                      itemCount: visibleDocuments.length,
                      itemBuilder: (context, index) =>
                          _buildDocument(visibleDocuments[index]),
                    ),
                  ),
          ),
        ],
      ),
    );
  }
}


