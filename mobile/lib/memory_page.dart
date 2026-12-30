import 'package:flutter/material.dart';
import 'services/memory_service.dart';
import 'suggestion_history_page.dart';

class MemoryPage extends StatefulWidget {
  const MemoryPage({super.key});

  @override
  State<MemoryPage> createState() => _MemoryPageState();
}

class _MemoryPageState extends State<MemoryPage> {
  final MemoryService _service = MemoryService();

  bool _loading = true;

  List<Map<String, dynamic>> _memories = [];

  static const Map<String, String> _categories = {
    'profile': 'Profil',
    'preference': 'Preferensi',
    'project': 'Proyek',
    'goal': 'Tujuan',
    'fact': 'Fakta',
    'other': 'Lainnya',
  };

  @override
  void initState() {
    super.initState();
    _loadMemories();
  }

  @override
  void dispose() {
    _service.dispose();
    super.dispose();
  }

  void _showMessage(String message) {
    if (!mounted) return;

    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(message), behavior: SnackBarBehavior.floating),
    );
  }

  Future<void> _loadMemories() async {
    if (!mounted) return;

    setState(() {
      _loading = true;
    });

    try {
      final result = await _service.getMemories();

      if (!mounted) return;

      setState(() {
        _memories = result;
      });
    } catch (error) {
      if (mounted) {
        _showMessage('Gagal mengambil memory: $error');
      }
    } finally {
      if (mounted) {
        setState(() {
          _loading = false;
        });
      }
    }
  }

  String _categoryLabel(String category) {
    return _categories[category] ?? 'Lainnya';
  }

  IconData _categoryIcon(String category) {
    switch (category) {
      case 'profile':
        return Icons.person_outline_rounded;
      case 'preference':
        return Icons.tune_rounded;
      case 'project':
        return Icons.work_outline_rounded;
      case 'goal':
        return Icons.flag_outlined;
      case 'fact':
        return Icons.lightbulb_outline_rounded;
      default:
        return Icons.bookmark_outline_rounded;
    }
  }

  Future<void> _openMemoryForm({Map<String, dynamic>? memory}) async {
    final controller = TextEditingController(
      text: memory?['content']?.toString() ?? '',
    );

    String selectedCategory = memory?['category']?.toString() ?? 'fact';

    final originalConfidence = memory?['confidence'];

    final confidence = originalConfidence is num
        ? originalConfidence.toDouble()
        : 1.0;

    final result = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (dialogContext) {
        return StatefulBuilder(
          builder: (context, setDialogState) {
            return AlertDialog(
              title: Text(memory == null ? 'Tambah Memory' : 'Edit Memory'),
              content: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    DropdownButtonFormField<String>(
                      initialValue: selectedCategory,
                      decoration: const InputDecoration(
                        labelText: 'Kategori memory',
                        border: OutlineInputBorder(),
                      ),
                      items: _categories.entries.map((entry) {
                        return DropdownMenuItem<String>(
                          value: entry.key,
                          child: Text(entry.value),
                        );
                      }).toList(),
                      onChanged: (value) {
                        if (value != null) {
                          setDialogState(() {
                            selectedCategory = value;
                          });
                        }
                      },
                    ),
                    const SizedBox(height: 16),
                    TextField(
                      controller: controller,
                      maxLines: 4,
                      maxLength: 2000,
                      decoration: const InputDecoration(
                        labelText: 'Informasi yang ingin diingat',
                        hintText:
                            'Contoh: Gue sedang mengembangkan proyek LifeMate...',
                        border: OutlineInputBorder(),
                        alignLabelWithHint: true,
                      ),
                    ),
                  ],
                ),
              ),
              actions: [
                TextButton(
                  onPressed: () {
                    Navigator.pop(dialogContext);
                  },
                  child: const Text('Batal'),
                ),
                FilledButton(
                  onPressed: () {
                    final content = controller.text.trim();

                    if (content.isEmpty) return;

                    Navigator.pop(dialogContext, {
                      'category': selectedCategory,
                      'content': content,
                      'confidence': confidence,
                    });
                  },
                  child: const Text('Simpan'),
                ),
              ],
            );
          },
        );
      },
    );

    // Dispose controller setelah frame penutupan dialog selesai.
    WidgetsBinding.instance.addPostFrameCallback((_) {
      controller.dispose();
    });

    if (result == null || !mounted) return;

    try {
      if (memory == null) {
        await _service.createMemory(
          category: result['category'] as String,
          content: result['content'] as String,
          confidence: result['confidence'] as double,
        );

        _showMessage('Memory berhasil disimpan.');
      } else {
        await _service.updateMemory(
          id: memory['id'].toString(),
          category: result['category'] as String,
          content: result['content'] as String,
          confidence: result['confidence'] as double,
        );

        _showMessage('Memory berhasil diperbarui.');
      }

      await _loadMemories();
    } catch (error) {
      _showMessage('Gagal menyimpan memory: $error');
    }
  }

  Future<void> _deleteMemory(Map<String, dynamic> memory) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) {
        return AlertDialog(
          icon: const Icon(
            Icons.warning_amber_rounded,
            color: Colors.orange,
            size: 32,
          ),
          title: const Text('Hapus Memory?'),
          content: const Text(
            'Informasi ini akan dihapus secara permanen. '
            'LifeMate tidak akan lagi menggunakan informasi '
            'tersebut sebagai memory.',
          ),
          actions: [
            TextButton(
              onPressed: () {
                Navigator.pop(dialogContext, false);
              },
              child: const Text('Batal'),
            ),
            FilledButton(
              style: FilledButton.styleFrom(backgroundColor: Colors.red),
              onPressed: () {
                Navigator.pop(dialogContext, true);
              },
              child: const Text('Hapus Permanen'),
            ),
          ],
        );
      },
    );

    if (confirmed != true || !mounted) return;

    try {
      await _service.deleteMemory(memory['id'].toString());

      _showMessage('Memory berhasil dihapus.');

      await _loadMemories();
    } catch (error) {
      _showMessage('Gagal menghapus memory: $error');
    }
  }

  Widget _buildMemoryCard(Map<String, dynamic> memory) {
    final category = memory['category']?.toString() ?? 'other';

    final confidence = memory['confidence'] is num
        ? ((memory['confidence'] as num) * 100).round()
        : 100;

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
                CircleAvatar(
                  radius: 18,
                  backgroundColor: const Color(0xFFE6EFF7),
                  child: Icon(
                    _categoryIcon(category),
                    color: Theme.of(context).colorScheme.primary,
                    size: 19,
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    _categoryLabel(category),
                    style: const TextStyle(
                      fontWeight: FontWeight.w600,
                      fontSize: 13,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Edit memory',
                  visualDensity: VisualDensity.compact,
                  onPressed: () {
                    _openMemoryForm(memory: memory);
                  },
                  icon: const Icon(Icons.edit_outlined, size: 20),
                ),
                IconButton(
                  tooltip: 'Hapus memory',
                  visualDensity: VisualDensity.compact,
                  color: Colors.red,
                  onPressed: () {
                    _deleteMemory(memory);
                  },
                  icon: const Icon(Icons.delete_outline_rounded, size: 20),
                ),
              ],
            ),
            const SizedBox(height: 10),
            Text(
              memory['content']?.toString() ?? '',
              style: const TextStyle(fontSize: 14, height: 1.5),
            ),
            const SizedBox(height: 12),
            Text(
              'Keyakinan informasi: $confidence%',
              style: TextStyle(fontSize: 11, color: Colors.grey.shade600),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildEmptyState() {
    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 28, vertical: 55),
      child: Column(
        children: [
          Icon(
            Icons.psychology_outlined,
            size: 58,
            color: Colors.grey.shade400,
          ),
          const SizedBox(height: 16),
          const Text(
            'Belum ada Memory',
            style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold),
          ),
          const SizedBox(height: 8),
          Text(
            'Tambahkan informasi penting agar LifeMate '
            'dapat mengingatnya di percakapan berikutnya.',
            textAlign: TextAlign.center,
            style: TextStyle(
              fontSize: 13,
              height: 1.5,
              color: Colors.grey.shade600,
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
          'Memory LifeMate',
          style: TextStyle(fontWeight: FontWeight.bold),
        ),
        actions: [
          IconButton(
            tooltip: 'Riwayat saran memory',
            onPressed: () {
              Navigator.of(context).push(
                MaterialPageRoute<void>(
                  builder: (_) => const SuggestionHistoryPage(),
                ),
              );
            },
            icon: const Icon(Icons.history_edu_rounded),
          ),
          IconButton(
            tooltip: 'Refresh memory',
            onPressed: _loading ? null : _loadMemories,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: _loading ? null : () => _openMemoryForm(),
        icon: const Icon(Icons.add_rounded),
        label: const Text('Tambah Memory'),
      ),
      body: _loading && _memories.isEmpty
          ? const Center(child: CircularProgressIndicator())
          : RefreshIndicator(
              onRefresh: _loadMemories,
              child: ListView(
                physics: const AlwaysScrollableScrollPhysics(),
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 100),
                children: [
                  Container(
                    padding: const EdgeInsets.all(17),
                    decoration: BoxDecoration(
                      color: const Color(0xFFE6EFF7),
                      borderRadius: BorderRadius.circular(17),
                    ),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.psychology_alt_rounded,
                          size: 34,
                          color: Color(0xFF326B91),
                        ),
                        const SizedBox(width: 13),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Text(
                                'Long-Term Memory',
                                style: TextStyle(
                                  fontWeight: FontWeight.bold,
                                  fontSize: 15,
                                  color: Color(0xFF202938),
                                ),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                '${_memories.length} informasi tersimpan',
                                style: const TextStyle(
                                  fontSize: 12,
                                  color: Color(0xFF526477),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 22),
                  const Text(
                    'Informasi yang Diingat',
                    style: TextStyle(fontSize: 16, fontWeight: FontWeight.bold),
                  ),
                  const SizedBox(height: 12),
                  if (_memories.isEmpty)
                    _buildEmptyState()
                  else
                    ..._memories.map(_buildMemoryCard),
                ],
              ),
            ),
    );
  }
}
