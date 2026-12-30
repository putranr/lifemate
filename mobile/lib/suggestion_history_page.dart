import 'package:flutter/material.dart';

import 'services/memory_service.dart';

class SuggestionHistoryPage extends StatefulWidget {
  const SuggestionHistoryPage({super.key});

  @override
  State<SuggestionHistoryPage> createState() => _SuggestionHistoryPageState();
}

class _SuggestionHistoryPageState extends State<SuggestionHistoryPage> {
  final MemoryService _service = MemoryService();

  final Set<String> _processingIds = {};

  List<Map<String, dynamic>> _suggestions = [];

  String _filter = 'pending';
  bool _loading = true;

  static const categories = {
    'profile': 'Profil',
    'preference': 'Preferensi',
    'project': 'Proyek',
    'goal': 'Tujuan',
    'fact': 'Fakta',
    'other': 'Lainnya',
  };

  static const statusLabels = {
    'pending': 'Menunggu',
    'approved': 'Disetujui',
    'rejected': 'Ditolak',
    'duplicate': 'Duplikat',
  };

  @override
  void initState() {
    super.initState();
    _loadSuggestions();
  }

  @override
  void dispose() {
    _service.dispose();
    super.dispose();
  }

  void _showMessage(String value) {
    if (!mounted) return;

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(value), behavior: SnackBarBehavior.floating),
    );
  }

  Future<void> _loadSuggestions() async {
    setState(() {
      _loading = true;
    });

    try {
      final result = await _service.getMemorySuggestions(
        status: _filter == 'all' ? null : _filter,
      );

      if (!mounted) return;

      setState(() {
        _suggestions = result;
      });
    } catch (error) {
      if (mounted) {
        _showMessage('Gagal mengambil riwayat: $error');
      }
    } finally {
      if (mounted) {
        setState(() {
          _loading = false;
        });
      }
    }
  }

  Future<void> _processSuggestion(
    Map<String, dynamic> suggestion,
    bool approve,
  ) async {
    final action = suggestion['action']?.toString() ?? 'create';
    final status = suggestion['status']?.toString() ?? 'pending';

    if (action == 'duplicate') {
      _showMessage('Informasi ini sudah tersimpan. Tidak perlu diproses lagi.');
      return;
    }

    final canProcessAction =
        action == 'create' || action == 'update' || action == 'conflict';

    if (!canProcessAction) {
      _showMessage('Jenis saran Memory tidak dikenali.');
      return;
    }

    if (status != 'pending') {
      _showMessage('Hanya saran berstatus pending yang dapat diproses.');
      return;
    }

    final id = suggestion['id']?.toString();

    if (id == null || id.isEmpty || _processingIds.contains(id)) {
      return;
    }

    setState(() {
      _processingIds.add(id);
    });

    try {
      if (approve) {
        await _service.approveSuggestion(id);
      } else {
        await _service.rejectSuggestion(id);
      }

      if (!mounted) return;

      _showMessage(
        approve
            ? (action == 'update' || action == 'conflict'
                  ? 'Memory berhasil diperbarui.'
                  : 'Memory baru berhasil disimpan.')
            : 'Usulan berhasil ditolak.',
      );

      await _loadSuggestions();
    } catch (error) {
      if (mounted) {
        _showMessage('Gagal memproses usulan: $error');
      }
    } finally {
      if (mounted) {
        setState(() {
          _processingIds.remove(id);
        });
      }
    }
  }

  String _formatDate(dynamic value) {
    if (value is! String) return '';

    final date = DateTime.tryParse(value)?.toLocal();

    if (date == null) return '';

    String two(int n) => n.toString().padLeft(2, '0');

    return '${two(date.day)}/${two(date.month)}/${date.year}'
        ' ${two(date.hour)}:${two(date.minute)}';
  }

  Color _statusColor(String status) {
    switch (status) {
      case 'approved':
        return Colors.green;
      case 'rejected':
        return Colors.red;
      case 'pending':
        return Colors.orange;
      default:
        return Colors.blueGrey;
    }
  }

  Widget _buildSuggestionCard(Map<String, dynamic> suggestion) {
    final id = suggestion['id']?.toString() ?? '';
    final action = suggestion['action']?.toString() ?? 'create';
    final status = suggestion['status']?.toString() ?? 'pending';

    final content = suggestion['content']?.toString() ?? '';
    final previous = suggestion['previous_content']?.toString() ?? '';
    final reason = suggestion['reason']?.toString() ?? '';
    final category = suggestion['category']?.toString() ?? 'other';

    final isConflict = action == 'conflict';
    final isDuplicate = action == 'duplicate';
    final isUpdate = action == 'update' || isConflict;
    final isPending = status == 'pending';

    final processing = _processingIds.contains(id);

    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      elevation: 0,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(16),
        side: const BorderSide(color: Color(0xFFE7EAF0)),
      ),
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  isConflict
                      ? Icons.warning_amber_rounded
                      : isDuplicate
                      ? Icons.check_circle_outline_rounded
                      : isUpdate
                      ? Icons.edit_note_rounded
                      : Icons.psychology_alt_rounded,
                  color: isConflict
                      ? Colors.orange.shade800
                      : const Color(0xFF326B91),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    isDuplicate
                        ? 'Informasi Sudah Diingat'
                        : isConflict
                        ? 'Konflik Memory'
                        : isUpdate
                        ? 'Pembaruan Memory'
                        : 'Memory Baru',
                    style: const TextStyle(fontWeight: FontWeight.bold),
                  ),
                ),
                Chip(
                  label: Text(
                    statusLabels[status] ?? status,
                    style: const TextStyle(fontSize: 10),
                  ),
                  backgroundColor: _statusColor(status).withValues(alpha: 0.12),
                  side: BorderSide.none,
                  visualDensity: VisualDensity.compact,
                ),
              ],
            ),
            const SizedBox(height: 12),

            if (isUpdate && previous.isNotEmpty) ...[
              Text(
                isConflict
                    ? 'Informasi lama yang bertentangan'
                    : 'Memory sebelumnya',
                style: const TextStyle(
                  fontSize: 11,
                  color: Colors.grey,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 5),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: const Color(0xFFF2F4F7),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: Text(
                  previous,
                  style: const TextStyle(fontSize: 12, height: 1.5),
                ),
              ),
              const SizedBox(height: 10),
              Text(
                isConflict ? 'Usulan penggantian' : 'Usulan terbaru',
                style: const TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 5),
            ],

            Text(content, style: const TextStyle(fontSize: 13, height: 1.5)),

            if (isDuplicate) ...[
              const SizedBox(height: 8),
              const Text(
                'Informasi ini sudah tercakup dalam memory lama. Tidak ada memory baru yang dibuat.',
                style: TextStyle(fontSize: 11, color: Color(0xFF526477)),
              ),
            ],

            if (reason.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text(
                reason,
                style: TextStyle(
                  color: Colors.grey.shade600,
                  fontSize: 11,
                  fontStyle: FontStyle.italic,
                ),
              ),
            ],

            const SizedBox(height: 10),
            Text(
              'Kategori: ${categories[category] ?? category}',
              style: const TextStyle(fontSize: 11, color: Color(0xFF526477)),
            ),
            Text(
              'Dibuat: ${_formatDate(suggestion['created_at'])}',
              style: const TextStyle(fontSize: 10, color: Colors.grey),
            ),

            if (isPending &&
                (action == 'create' || action == 'update' || isConflict)) ...[
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: processing
                          ? null
                          : () => _processSuggestion(suggestion, false),
                      child: const Text('Tolak'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: FilledButton(
                      onPressed: processing
                          ? null
                          : () => _processSuggestion(suggestion, true),
                      style: FilledButton.styleFrom(
                        backgroundColor: isConflict
                            ? Colors.orange.shade800
                            : const Color(0xFF326B91),
                      ),
                      child: processing
                          ? const SizedBox(
                              width: 17,
                              height: 17,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Colors.white,
                              ),
                            )
                          : Text(
                              isConflict
                                  ? 'Setujui Perubahan'
                                  : isUpdate
                                  ? 'Perbarui'
                                  : 'Setujui',
                            ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildEmptyState() {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 60),
      child: Column(
        children: [
          Icon(Icons.history_rounded, size: 56, color: Colors.grey.shade400),
          const SizedBox(height: 14),
          const Text(
            'Belum ada riwayat saran',
            style: TextStyle(fontWeight: FontWeight.bold, fontSize: 16),
          ),
          const SizedBox(height: 7),
          Text(
            'Saran memory dari percakapan LifeMate akan muncul di sini.',
            textAlign: TextAlign.center,
            style: TextStyle(
              color: Colors.grey.shade600,
              fontSize: 12,
              height: 1.5,
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text(
          'Riwayat Saran Memory',
          style: TextStyle(fontWeight: FontWeight.bold),
        ),
        actions: [
          IconButton(
            tooltip: 'Refresh',
            onPressed: _loading ? null : _loadSuggestions,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: Column(
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(16, 14, 16, 4),
            child: DropdownButtonFormField<String>(
              initialValue: _filter,
              decoration: const InputDecoration(
                labelText: 'Filter status',
                border: OutlineInputBorder(),
                contentPadding: EdgeInsets.symmetric(
                  horizontal: 12,
                  vertical: 8,
                ),
              ),
              items: const [
                DropdownMenuItem(
                  value: 'pending',
                  child: Text('Menunggu persetujuan'),
                ),
                DropdownMenuItem(value: 'approved', child: Text('Disetujui')),
                DropdownMenuItem(value: 'rejected', child: Text('Ditolak')),
                DropdownMenuItem(value: 'duplicate', child: Text('Duplikat')),
                DropdownMenuItem(value: 'all', child: Text('Semua riwayat')),
              ],
              onChanged: _loading
                  ? null
                  : (value) {
                      if (value == null) return;

                      setState(() {
                        _filter = value;
                      });

                      _loadSuggestions();
                    },
            ),
          ),
          Expanded(
            child: _loading && _suggestions.isEmpty
                ? const Center(child: CircularProgressIndicator())
                : RefreshIndicator(
                    onRefresh: _loadSuggestions,
                    child: _suggestions.isEmpty
                        ? ListView(
                            physics: const AlwaysScrollableScrollPhysics(),
                            children: [_buildEmptyState()],
                          )
                        : ListView.builder(
                            physics: const AlwaysScrollableScrollPhysics(),
                            padding: const EdgeInsets.fromLTRB(16, 12, 16, 24),
                            itemCount: _suggestions.length,
                            itemBuilder: (context, index) {
                              return _buildSuggestionCard(_suggestions[index]);
                            },
                          ),
                  ),
          ),
        ],
      ),
    );
  }
}
