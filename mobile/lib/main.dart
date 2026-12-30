import 'package:flutter/material.dart';
import 'package:lifemate/auth_gate.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:lifemate/services/api_service.dart';
import 'package:lifemate/services/memory_service.dart';
import 'package:lifemate/services/document_service.dart';
import 'package:lifemate/memory_page.dart';
import 'package:lifemate/document_page.dart';
import 'package:shared_preferences/shared_preferences.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const LifeMateApp());
}

const Color primaryColor = Color(0xFF8B5CF6);
const Color backgroundColor = Color(0xFF0B1020);
const Color surfaceColor = Color(0xFF171D2E);
const Color textColor = Color(0xFFF4F5FA);
const Color mutedTextColor = Color(0xFFB8C0D7);
const Color assistantBubbleColor = Color(0xFF171D2E);
const Color assistantCardColor = Color(0xFF1A2140);

class LifeMateApp extends StatelessWidget {
  const LifeMateApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'LifeMate',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        scaffoldBackgroundColor: backgroundColor,
        cardColor: surfaceColor,
        colorScheme: ColorScheme.fromSeed(
          seedColor: primaryColor,
          brightness: Brightness.dark,
          surface: surfaceColor,
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: backgroundColor,
          foregroundColor: textColor,
          surfaceTintColor: Colors.transparent,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: const Color(0xFF111729),
          indicatorColor: primaryColor.withValues(alpha: 0.22),
          labelTextStyle: WidgetStateProperty.resolveWith((states) {
            final selected = states.contains(WidgetState.selected);
            return TextStyle(
              color: selected ? const Color(0xFFC4B5FD) : const Color(0xFF8992A8),
              fontSize: 11,
              fontWeight: selected ? FontWeight.w600 : FontWeight.w500,
            );
          }),
        ),
        fontFamily: 'Roboto',
      ),
      home: const AuthGate(child: ChatPage()),
    );
  }
}

class ChatPage extends StatefulWidget {
  const ChatPage({super.key});

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  final TextEditingController _controller = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  final List<ChatMessage> _messages = [];
  final List<Map<String, dynamic>> _selectedChatDocuments = [];

  final ApiService _apiService = ApiService();
  final MemoryService _memoryService = MemoryService();
  final DocumentService _documentService = DocumentService();

  bool _isCheckingBackend = true;
  bool _backendConnected = false;
  bool _isSending = false;
  final Set<String> _downloadingDocumentIds = {};
  String? _conversationId;

  final SharedPreferencesAsync _preferences = SharedPreferencesAsync();

  static const String _lastConversationKey = 'lifemate_last_conversation_id';

  bool _isLoadingHistory = false;
  bool _isHome = true;
  int _selectedTab = 0;

  @override
  void initState() {
    super.initState();
    _checkBackend();
    _restoreLastConversation();
  }

  Future<void> _checkBackend() async {
    if (!mounted) return;

    setState(() {
      _isCheckingBackend = true;
    });

    try {
      final response = await _apiService.getHealth();

      if (!mounted) return;

      setState(() {
        _backendConnected = response['status'] == 'healthy';
        _isCheckingBackend = false;
      });
    } catch (e) {
      if (!mounted) return;

      setState(() {
        _backendConnected = false;
        _isCheckingBackend = false;
      });
    }
  }

  @override
  void dispose() {
    _controller.dispose();
    _scrollController.dispose();
    _apiService.dispose();
    _memoryService.dispose();
    _documentService.dispose();
    super.dispose();
  }

  Future<void> _restoreLastConversation() async {
    try {
      final savedId = await _preferences.getString(_lastConversationKey);

      if (savedId != null && savedId.trim().isNotEmpty && mounted) {
        await _loadConversation(savedId, showError: false);
        if (mounted) setState(() => _isHome = true);
      }
    } catch (error) {
      debugPrint('LifeMate session restore error: $error');
    }
  }

  Future<void> _loadConversation(
    String conversationId, {
    bool showError = true,
    bool showChat = true,
  }) async {
    if (_isSending || _isLoadingHistory || !mounted) return;

    setState(() {
      _isLoadingHistory = true;
    });

    try {
      final rows = await _apiService.getConversationMessages(conversationId);

      final restoredMessages = <ChatMessage>[];

      for (final row in rows) {
        final role = row['role']?.toString();

        if (role == 'user' || role == 'assistant') {
          restoredMessages.add(
            ChatMessage(
              text: row['content']?.toString() ?? '',
              isUser: role == 'user',
              attachments: row['attachments'] is List
                  ? (row['attachments'] as List)
                        .whereType<Map>()
                        .map((item) => Map<String, dynamic>.from(item))
                        .toList()
                  : const [],
            ),
          );
        }
      }

      if (!mounted) return;

      setState(() {
        _conversationId = conversationId;
        _isHome = !showChat;

        _messages
          ..clear()
          ..addAll(restoredMessages);

        _controller.clear();
        _selectedChatDocuments.clear();
      });

      await _preferences.setString(_lastConversationKey, conversationId);

      _scrollToBottom();
    } catch (error) {
      debugPrint('Load conversation error: $error');

      if (showError && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Gagal membuka percakapan: $error'),
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _isLoadingHistory = false;
        });
      }
    }
  }

  Future<void> _startNewChat() async {
    if (_isSending || _isLoadingHistory) return;

    await _preferences.remove(_lastConversationKey);

    if (!mounted) return;

    setState(() {
      _conversationId = null;
      _isHome = false;
      _messages.clear();
      _controller.clear();
      _selectedChatDocuments.clear();
    });
  }

  String _formatConversationDate(dynamic value) {
    if (value is! String) return '';

    final date = DateTime.tryParse(value)?.toLocal();

    if (date == null) return '';

    String twoDigits(int number) {
      return number.toString().padLeft(2, '0');
    }

    return '${twoDigits(date.day)}/${twoDigits(date.month)}/${date.year}'
        ' - ${twoDigits(date.hour)}:${twoDigits(date.minute)}';
  }

  Future<void> _showChatHistory() async {
    if (_isSending || _isLoadingHistory) return;

    setState(() {
      _isLoadingHistory = true;
    });

    List<Map<String, dynamic>> conversations = [];

    try {
      conversations = await _apiService.getConversations();
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Gagal mengambil riwayat: $error'),
            behavior: SnackBarBehavior.floating,
          ),
        );
      }
      return;
    } finally {
      if (mounted) {
        setState(() {
          _isLoadingHistory = false;
        });
      }
    }

    if (!mounted) return;

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      builder: (sheetContext) {
        return SafeArea(
          child: SizedBox(
            height: MediaQuery.of(sheetContext).size.height * 0.72,
            child: Column(
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(20, 4, 12, 12),
                  child: Row(
                    children: [
                      const Expanded(
                        child: Text(
                          'Riwayat Percakapan',
                          style: TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: 'Chat baru',
                        onPressed: () {
                          Navigator.of(sheetContext).pop();
                          _startNewChat();
                        },
                        icon: const Icon(Icons.add_comment_outlined),
                      ),
                    ],
                  ),
                ),
                const Divider(height: 1),
                Expanded(
                  child: conversations.isEmpty
                      ? Center(
                          child: Column(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                Icons.chat_bubble_outline,
                                size: 42,
                                color: Colors.grey.shade400,
                              ),
                              const SizedBox(height: 12),
                              const Text('Belum ada percakapan.'),
                              const SizedBox(height: 5),
                              Text(
                                'Percakapan baru akan muncul di sini.',
                                style: TextStyle(
                                  fontSize: 12,
                                  color: mutedTextColor,
                                ),
                              ),
                            ],
                          ),
                        )
                      : ListView.separated(
                          itemCount: conversations.length,
                          separatorBuilder: (_, _) => const Divider(height: 1),
                          itemBuilder: (context, index) {
                            final item = conversations[index];

                            final id = item['id']?.toString() ?? '';

                            final title =
                                item['title']?.toString() ?? 'Percakapan baru';

                            return ListTile(
                              leading: const CircleAvatar(
                                child: Icon(
                                  Icons.chat_bubble_outline,
                                  size: 19,
                                ),
                              ),
                              title: Text(
                                title,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                              ),
                              subtitle: Text(
                                _formatConversationDate(item['updated_at']),
                              ),
                              trailing: id == _conversationId
                                  ? const Icon(
                                      Icons.check_circle,
                                      color: primaryColor,
                                    )
                                  : null,
                              onTap: id.isEmpty
                                  ? null
                                  : () {
                                      Navigator.of(sheetContext).pop();
                                      _loadConversation(id);
                                    },
                            );
                          },
                        ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 300),
          curve: Curves.easeOut,
        );
      }
    });
  }

  void _openQuickChat(String prompt) {
    if (_isSending || _isLoadingHistory) return;

    setState(() {
      _selectedTab = 0;
      _isHome = false;
      _controller.text = prompt;
    });

    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _sendMessage();
    });
  }

  Future<void> _sendMessage() async {
    if (_isSending || _isLoadingHistory) return;

    final message = _controller.text.trim();
    final selectedDocuments = List<Map<String, dynamic>>.from(
      _selectedChatDocuments,
    );

    if (message.isEmpty && selectedDocuments.isEmpty) return;

    final documentIds = selectedDocuments
        .map((document) => document['id']?.toString() ?? '')
        .where((id) => id.isNotEmpty)
        .toList();

    if (documentIds.length != selectedDocuments.length) {
      _showChatAttachmentMessage(
        'Ada dokumen yang tidak memiliki ID. Pilih ulang dokumen tersebut.',
      );
      return;
    }

    // Kirim maksimal 10 pesan sebelumnya sebagai konteks.
    final history = _messages
        .skip(_messages.length > 10 ? _messages.length - 10 : 0)
        .map(
          (item) => <String, String>{
            'role': item.isUser ? 'user' : 'assistant',
            'content': item.text,
          },
        )
        .toList();

    final userText = message.isEmpty
        ? 'Tolong analisis dokumen yang gue lampirkan.'
        : message;

    setState(() {
      _isHome = false;
      _messages.add(
        ChatMessage(
          text: userText,
          isUser: true,
          attachments: selectedDocuments,
        ),
      );
      _isSending = true;
    });

    _controller.clear();
    _scrollToBottom();

    try {
      final response = await _apiService.sendChat(
        message,
        conversationId: _conversationId,
        history: history,
        documentIds: documentIds,
      );

      final returnedConversationId = response['conversation_id'];

      if (returnedConversationId is String &&
          returnedConversationId.isNotEmpty) {
        _conversationId = returnedConversationId;

        await _preferences.setString(
          _lastConversationKey,
          returnedConversationId,
        );
      }

      if (!mounted) return;

      final answer = response['reply'].toString().trim();
      final rawSuggestion = response['memory_suggestion'];

      final Map<String, dynamic>? memorySuggestion = rawSuggestion is Map
          ? Map<String, dynamic>.from(rawSuggestion)
          : null;

      final rawAttachments = response['attachments'];
      final attachments = rawAttachments is List
          ? rawAttachments
                .whereType<Map>()
                .map((item) => Map<String, dynamic>.from(item))
                .toList()
          : <Map<String, dynamic>>[];

      setState(() {
        _messages.add(
          ChatMessage(
            text: answer,
            isUser: false,
            memorySuggestion: memorySuggestion,
            attachments: attachments,
          ),
        );

        // Hapus pilihan hanya setelah backend berhasil merespons.
        _selectedChatDocuments.clear();
      });

      _scrollToBottom();
    } catch (error) {
      if (!mounted) return;

      setState(() {
        _messages.add(
          ChatMessage(
            text:
                'Maaf, gue belum bisa memproses pesan ini. '
                'Coba lagi ya.\n\nDetail: $error',
            isUser: false,
          ),
        );
      });

      _scrollToBottom();
    } finally {
      if (mounted) {
        setState(() {
          _isSending = false;
        });

        _scrollToBottom();
      }
    }
  }

  void _showChatAttachmentMessage(String message) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  Future<void> _approveMemorySuggestion(ChatMessage message) async {
    final suggestion = message.memorySuggestion;

    if (suggestion == null || message.memoryHandled || message.isSavingMemory) {
      return;
    }
    final action = suggestion['action']?.toString() ?? 'create';
    final canProcessAction =
        action == 'create' || action == 'update' || action == 'conflict';

    if (!canProcessAction) {
      _showMemoryActionError(
        action == 'duplicate'
            ? 'Informasi ini sudah tersimpan. Tidak perlu diproses lagi.'
            : 'Jenis saran Memory tidak dikenali.',
      );
      return;
    }

    final suggestionId = suggestion['id']?.toString();

    if (suggestionId == null || suggestionId.isEmpty) {
      _showMemoryActionError(
        'ID riwayat saran tidak ditemukan. Muat ulang percakapan.',
      );
      return;
    }

    setState(() {
      message.isSavingMemory = true;
    });

    try {
      await _memoryService.approveSuggestion(suggestionId);

      if (!mounted) return;

      setState(() {
        message.isSavingMemory = false;
        message.memoryHandled = true;
      });

      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            action == 'update' || action == 'conflict'
                ? 'Memory berhasil diperbarui.'
                : 'Memory berhasil disimpan ke LifeMate.',
          ),
          behavior: SnackBarBehavior.floating,
        ),
      );
    } catch (error) {
      if (!mounted) return;

      setState(() {
        message.isSavingMemory = false;
      });

      _showMemoryActionError('Gagal menyetujui saran: $error');
    }
  }

  Future<void> _rejectMemorySuggestion(ChatMessage message) async {
    final suggestion = message.memorySuggestion;

    if (suggestion == null || message.memoryHandled || message.isSavingMemory) {
      return;
    }
    final action = suggestion['action']?.toString() ?? 'create';
    final canProcessAction =
        action == 'create' || action == 'update' || action == 'conflict';

    if (!canProcessAction) {
      _showMemoryActionError(
        action == 'duplicate'
            ? 'Informasi ini sudah tersimpan. Tidak perlu diproses lagi.'
            : 'Jenis saran Memory tidak dikenali.',
      );
      return;
    }

    final suggestionId = suggestion['id']?.toString();

    if (suggestionId == null || suggestionId.isEmpty) {
      _showMemoryActionError('ID riwayat saran tidak ditemukan.');
      return;
    }

    setState(() {
      message.isSavingMemory = true;
    });

    try {
      await _memoryService.rejectSuggestion(suggestionId);

      if (!mounted) return;

      setState(() {
        message.isSavingMemory = false;
        message.memoryHandled = true;
      });

      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Saran ditolak dan dicatat dalam riwayat.'),
          behavior: SnackBarBehavior.floating,
        ),
      );
    } catch (error) {
      if (!mounted) return;

      setState(() {
        message.isSavingMemory = false;
      });

      _showMemoryActionError('Gagal menolak saran: $error');
    }
  }

  void _showMemoryActionError(String message) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(message), behavior: SnackBarBehavior.floating),
    );
  }

  void _showComingSoon(String feature) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('$feature akan segera kita aktifkan.'),
        behavior: SnackBarBehavior.floating,
      ),
    );
  }

  Widget _buildSuggestion(
    IconData icon,
    String title,
    String subtitle, {
    required Color accent,
    required VoidCallback onTap,
  }) {
    return Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(22),
        child: Ink(
          padding: const EdgeInsets.fromLTRB(10, 11, 10, 10),
          decoration: BoxDecoration(
            color: const Color(0xFF1A2140),
            borderRadius: BorderRadius.circular(22),
            border: Border.all(color: accent.withValues(alpha: 0.25)),
            boxShadow: [
              BoxShadow(
                color: accent.withValues(alpha: 0.08),
                blurRadius: 12,
                spreadRadius: 0,
              ),
            ],
          ),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            children: [
              Container(
                width: 40,
                height: 40,
                decoration: BoxDecoration(
                  color: accent.withValues(alpha: 0.15),
                  borderRadius: BorderRadius.circular(13),
                ),
                child: Icon(icon, color: accent, size: 22),
              ),
              const SizedBox(height: 8),
              Text(
                title,
                textAlign: TextAlign.center,
                maxLines: 2,
                style: const TextStyle(
                  color: textColor,
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 3),
              Text(
                subtitle,
                textAlign: TextAlign.center,
                maxLines: 2,
                style: const TextStyle(
                  color: Color(0xFF9AA4C0),
                  fontSize: 9,
                  height: 1.2,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildActivityCard({
    required IconData icon,
    required Color accent,
    required String title,
    required String description,
    required String detail,
    required VoidCallback onTap,
  }) {
    return Material(
      color: Colors.transparent,
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(20),
        child: Container(
          margin: const EdgeInsets.only(bottom: 9),
          padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 10),
          decoration: BoxDecoration(
            color: const Color(0xFF1A2140),
            borderRadius: BorderRadius.circular(17),
            border: Border.all(color: accent.withValues(alpha: 0.2)),
          ),
          child: Row(
            children: [
              Container(
                width: 48,
                height: 48,
                decoration: BoxDecoration(
                  color: accent.withValues(alpha: 0.16),
                  borderRadius: BorderRadius.circular(15),
                ),
                child: Icon(icon, color: accent, size: 25),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(title, style: const TextStyle(color: textColor, fontWeight: FontWeight.w700, fontSize: 13)),
                    const SizedBox(height: 4),
                    Text(description, style: const TextStyle(color: Color(0xFFE1E5F2), fontSize: 11)),
                    const SizedBox(height: 2),
                    Text(detail, style: const TextStyle(color: Color(0xFF929DB8), fontSize: 9)),
                  ],
                ),
              ),
              const Icon(Icons.chevron_right_rounded, color: Color(0xFFB9A2FF), size: 21),
            ],
          ),
        ),
      ),
    );
  }

  Widget _buildWelcome() {
    final compact = MediaQuery.sizeOf(context).width < 390;
    return SingleChildScrollView(
      physics: const BouncingScrollPhysics(),
      padding: EdgeInsets.fromLTRB(compact ? 15 : 20, 12, compact ? 15 : 20, 18),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(16, 15, 14, 13),
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(22),
              gradient: const LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [Color(0xFF292052), Color(0xFF171D39), Color(0xFF12182D)],
              ),
              border: Border.all(color: const Color(0xFF8B5CF6).withValues(alpha: 0.28)),
              boxShadow: [
                BoxShadow(color: const Color(0xFF8B5CF6).withValues(alpha: 0.13), blurRadius: 28, offset: const Offset(0, 10)),
              ],
            ),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.center,
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          RichText(
                            text: const TextSpan(
                              style: TextStyle(fontSize: 23, fontWeight: FontWeight.w800, color: textColor),
                              children: [
                                TextSpan(text: 'Halo, '),
                                TextSpan(text: 'Putra!', style: TextStyle(color: Color(0xFFB68CFF))),
                                TextSpan(text: ' 👋'),
                              ],
                            ),
                          ),
                          const SizedBox(height: 8),
                          const Text('Ada yang bisa LifeMate bantu hari ini?', style: TextStyle(color: Color(0xFFB8C0D7), fontSize: 13, height: 1.4)),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    Container(
                      width: 62,
                      height: 62,
                      decoration: BoxDecoration(
                        shape: BoxShape.circle,
                        color: const Color(0xFF8B5CF6).withValues(alpha: 0.17),
                        boxShadow: [BoxShadow(color: const Color(0xFF9B6BFF).withValues(alpha: 0.22), blurRadius: 24)],
                      ),
                      child: const Icon(Icons.smart_toy_rounded, color: Color(0xFFD4BFFF), size: 39),
                    ),
                  ],
                ),
                const SizedBox(height: 11),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                  decoration: BoxDecoration(color: const Color(0xFF8B5CF6).withValues(alpha: 0.2), borderRadius: BorderRadius.circular(30)),
                  child: const Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.auto_awesome_rounded, color: Color(0xFFD4BFFF), size: 15),
                      SizedBox(width: 7),
                      Text('AI Assistant Pribadi', style: TextStyle(color: Color(0xFFD4BFFF), fontSize: 11, fontWeight: FontWeight.w700)),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
                _buildComposer(),
                const SizedBox(height: 8),
                Row(
                  children: [
                    Icon(Icons.circle, size: 7, color: _isCheckingBackend ? Colors.orange : _backendConnected ? const Color(0xFF4ADE80) : Colors.redAccent),
                    const SizedBox(width: 6),
                    Text(
                      _isCheckingBackend ? 'Menghubungkan LifeMate...' : _backendConnected ? 'LifeMate siap membantu' : 'Backend belum terhubung',
                      style: const TextStyle(color: Color(0xFF9AA4C0), fontSize: 10),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const SizedBox(height: 17),
          const Text('AKSES CEPAT', style: TextStyle(color: Color(0xFF929DB8), fontSize: 11, fontWeight: FontWeight.w800, letterSpacing: 1.2)),
          const SizedBox(height: 9),
          GridView.count(
            crossAxisCount: 2,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            crossAxisSpacing: 10,
            mainAxisSpacing: 10,
            childAspectRatio: compact ? 1.34 : 1.38,
            children: [
              _buildSuggestion(
                Icons.calendar_month_rounded,
                'Buat Jadwal',
                'Atur aktivitasmu',
                accent: const Color(0xFFC084FC),
                onTap: () => _openQuickChat(
                  'Bantu saya membuat jadwal kegiatan. Tanyakan informasi yang diperlukan seperti nama kegiatan, tanggal, waktu, dan detail lainnya. Setelah lengkap, bantu saya menyiapkan jadwal untuk disimpan.',
                ),
              ),
              _buildSuggestion(
                Icons.edit_note_rounded,
                'Tulis Catatan',
                'Simpan ide penting',
                accent: const Color(0xFF9B8AFB),
                onTap: () => _openQuickChat(
                  'Saya ingin membuat catatan baru. Bantu saya menyusun ide atau informasi menjadi catatan yang rapi, lalu tanyakan judul dan isi yang perlu dicatat.',
                ),
              ),
              _buildSuggestion(
                Icons.description_rounded,
                'Analisis Dokumen',
                'Baca dan pahami file',
                accent: const Color(0xFF7CC4FF),
                onTap: () => _openQuickChat(
                  'Saya ingin menganalisis dokumen. Bantu saya memahami isi dokumen dan pandu saya memilih atau mengunggah file yang ingin dianalisis.',
                ),
              ),
              _buildSuggestion(
                Icons.layers_rounded,
                'Kelola Memori',
                'Atur memori LifeMate',
                accent: const Color(0xFF67E8C1),
                onTap: () => _openQuickChat(
                  'Saya ingin mengelola memori LifeMate. Bantu saya meninjau informasi yang tersimpan, menjelaskan pilihan pengelolaannya, dan minta persetujuan saya sebelum menyimpan perubahan.',
                ),
              ),
            ],
          ),
          const SizedBox(height: 18),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              const Text('Ringkasan Aktivitas', style: TextStyle(color: textColor, fontSize: 16, fontWeight: FontWeight.w800)),
              TextButton(onPressed: () => setState(() => _selectedTab = 1), child: const Text('Lihat Semua  →', style: TextStyle(color: Color(0xFFB68CFF), fontSize: 11, fontWeight: FontWeight.w700))),
            ],
          ),
          const SizedBox(height: 4),
          _buildActivityCard(icon: Icons.calendar_month_rounded, accent: const Color(0xFFC084FC), title: 'Jadwal Terdekat', description: 'Belum ada jadwal yang ditampilkan', detail: 'Jadwal tersimpan akan muncul di sini', onTap: () => setState(() => _selectedTab = 1)),
          _buildActivityCard(icon: Icons.sticky_note_2_rounded, accent: const Color(0xFF7CB8FF), title: 'Catatan Terbaru', description: 'Belum ada catatan yang ditampilkan', detail: 'Catatan tersimpan akan muncul di sini', onTap: () => setState(() => _selectedTab = 2)),
          _buildActivityCard(icon: Icons.folder_open_rounded, accent: const Color(0xFF67E8C1), title: 'Dokumen Terakhir', description: 'Buka Document Manager', detail: 'Lihat dan kelola dokumen tersimpan', onTap: () => setState(() => _selectedTab = 3)),
        ],
      ),
    );
  }

  Widget _buildTypingIndicator() {
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 13),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(18),
          border: Border.all(color: const Color(0xFFE7EAF0)),
        ),
        child: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            SizedBox(
              width: 15,
              height: 15,
              child: CircularProgressIndicator(
                strokeWidth: 2,
                color: primaryColor,
              ),
            ),
            SizedBox(width: 10),
            Text(
              'LifeMate sedang berpikir...',
              style: TextStyle(fontSize: 12, color: Color(0xFF8993A2)),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildMessage(ChatMessage message) {
    return Align(
      alignment: message.isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: message.isUser
            ? CrossAxisAlignment.end
            : CrossAxisAlignment.start,
        children: [
          Container(
            constraints: const BoxConstraints(maxWidth: 290),
            margin: const EdgeInsets.symmetric(vertical: 6),
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            decoration: BoxDecoration(
              color: message.isUser ? primaryColor : assistantBubbleColor,
              borderRadius: BorderRadius.circular(18),
              border: message.isUser
                  ? null
                  : Border.all(color: const Color(0xFF303A5A)),
            ),
            child: message.isUser
                ? Text(
                    message.text,
                    style: const TextStyle(
                      color: Colors.white,
                      fontSize: 14,
                      height: 1.5,
                    ),
                  )
                : MarkdownBody(
                    data: message.text,
                    styleSheet: MarkdownStyleSheet.fromTheme(Theme.of(context))
                        .copyWith(
                          p: const TextStyle(
                            color: textColor,
                            fontSize: 14,
                            height: 1.5,
                          ),
                          strong: const TextStyle(
                            color: textColor,
                            fontWeight: FontWeight.bold,
                          ),
                          h1: const TextStyle(color: textColor, fontSize: 22, fontWeight: FontWeight.bold),
                          h2: const TextStyle(color: textColor, fontSize: 19, fontWeight: FontWeight.bold),
                          h3: const TextStyle(color: textColor, fontSize: 16, fontWeight: FontWeight.bold),
                          h4: const TextStyle(color: textColor, fontSize: 15, fontWeight: FontWeight.bold),
                          h5: const TextStyle(color: textColor, fontSize: 14, fontWeight: FontWeight.bold),
                          h6: const TextStyle(color: mutedTextColor, fontSize: 13, fontWeight: FontWeight.bold),
                          em: const TextStyle(color: mutedTextColor),
                          a: const TextStyle(color: Color(0xFFB9A2FF), decoration: TextDecoration.underline),
                          code: const TextStyle(color: Color(0xFFD6C7FF), backgroundColor: Color(0xFF252D49)),
                          blockquote: const TextStyle(color: mutedTextColor),
                          listBullet: const TextStyle(color: Color(0xFFB9A2FF)),
                          tableHead: const TextStyle(color: textColor, fontWeight: FontWeight.bold),
                          tableBody: const TextStyle(color: mutedTextColor),
                          horizontalRuleDecoration: const BoxDecoration(color: Color(0xFF303A5A)),
                        ),
                  ),
          ),
          if (message.isUser && message.attachments.isNotEmpty)
            _buildUserDocumentAttachments(message.attachments),
          if (!message.isUser)
            ...message.attachments.map(_buildDocumentAttachmentCard),
          if (!message.isUser &&
              message.memorySuggestion != null &&
              !message.memoryHandled)
            _buildMemorySuggestionCard(message),
        ],
      ),
    );
  }

  Widget _buildUserDocumentAttachments(
    List<Map<String, dynamic>> documents,
  ) {
    return Container(
      constraints: const BoxConstraints(maxWidth: 290),
      margin: const EdgeInsets.only(bottom: 8),
      child: Wrap(
        alignment: WrapAlignment.end,
        spacing: 6,
        runSpacing: 6,
        children: documents.map((document) {
          final name =
              document['original_filename']?.toString() ?? 'Dokumen';

          return Container(
            constraints: const BoxConstraints(maxWidth: 270),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
            decoration: BoxDecoration(
              color: const Color(0xFF222947),
              borderRadius: BorderRadius.circular(12),
              border: Border.all(color: const Color(0xFF354064)),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(
                  Icons.insert_drive_file_outlined,
                  size: 16,
                  color: primaryColor,
                ),
                const SizedBox(width: 6),
                Flexible(
                  child: Text(
                    name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12,
                      color: textColor,
                    ),
                  ),
                ),
              ],
            ),
          );
        }).toList(),
      ),
    );
  }

  Widget _buildDocumentAttachmentCard(Map<String, dynamic> document) {
    final id = document['id']?.toString() ?? '';
    final fileName = document['original_filename']?.toString() ?? 'Dokumen';
    final mimeType =
        document['mime_type']?.toString() ?? 'application/octet-stream';
    final rawSize = document['file_size'];
    final fileSize = rawSize is num
        ? rawSize.toInt()
        : int.tryParse(rawSize?.toString() ?? '') ?? 0;
    final isDownloading = _downloadingDocumentIds.contains(id);

    String sizeLabel() {
      if (fileSize < 1024) return '$fileSize B';
      if (fileSize < 1024 * 1024) {
        return '${(fileSize / 1024).toStringAsFixed(1)} KB';
      }
      return '${(fileSize / (1024 * 1024)).toStringAsFixed(2)} MB';
    }

    return Container(
      constraints: const BoxConstraints(maxWidth: 290),
      margin: const EdgeInsets.only(top: 4, bottom: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: assistantCardColor,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: const Color(0xFF354064)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 42,
                height: 42,
                decoration: BoxDecoration(
                  color: const Color(0xFF292052),
                  borderRadius: BorderRadius.circular(10),
                ),
                child: const Icon(
                  Icons.insert_drive_file_outlined,
                  color: primaryColor,
                  size: 23,
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      fileName,
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontWeight: FontWeight.w600,
                        fontSize: 13,
                        color: textColor,
                      ),
                    ),
                    const SizedBox(height: 3),
                    Text(
                      '${mimeType.split('/').last.toUpperCase()} · ${sizeLabel()}',
                      style: TextStyle(
                        fontSize: 11,
                        color: mutedTextColor,
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            child: OutlinedButton.icon(
              onPressed: id.isEmpty || isDownloading
                  ? null
                  : () => _downloadDocument(document),
              icon: isDownloading
                  ? const SizedBox(
                      width: 16,
                      height: 16,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.download_rounded, size: 18),
              label: Text(isDownloading ? 'Mengunduh...' : 'Download dokumen'),
            ),
          ),
        ],
      ),
    );
  }

  Future<void> _downloadDocument(Map<String, dynamic> document) async {
    final id = document['id']?.toString() ?? '';
    final fileName = document['original_filename']?.toString() ?? 'dokumen';
    final mimeType =
        document['mime_type']?.toString() ?? 'application/octet-stream';

    if (id.isEmpty || _downloadingDocumentIds.contains(id)) return;

    setState(() => _downloadingDocumentIds.add(id));

    try {
      final savedUri = await _documentService.downloadAndSaveDocument(
        documentId: id,
        fileName: fileName,
        mimeType: mimeType,
      );

      if (!mounted) return;

      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(
            content: Text(
              savedUri == null
                  ? 'Penyimpanan dokumen dibatalkan.'
                  : 'Dokumen berhasil disimpan: $fileName',
            ),
          ),
        );
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(content: Text('Gagal mengunduh dokumen: $error')),
        );
    } finally {
      if (mounted) {
        setState(() => _downloadingDocumentIds.remove(id));
      }
    }
  }

  Widget _buildMemorySuggestionCard(ChatMessage message) {
    final suggestion = message.memorySuggestion!;

    final action = suggestion['action']?.toString() ?? 'create';
    final isDuplicate = action == 'duplicate';
    final isConflict = action == 'conflict';
    final isUpdate = action == 'update' || isConflict;

    final category = suggestion['category']?.toString() ?? 'other';
    final content = suggestion['content']?.toString() ?? '';
    final previousContent = suggestion['previous_content']?.toString() ?? '';
    final reason = suggestion['reason']?.toString() ?? '';

    const labels = {
      'profile': 'Profil',
      'preference': 'Preferensi',
      'project': 'Proyek',
      'goal': 'Tujuan',
      'fact': 'Fakta',
      'other': 'Lainnya',
    };

    final title = isDuplicate
        ? 'Informasi Sudah Diingat'
        : isConflict
        ? 'Konflik Memory'
        : isUpdate
        ? 'Pembaruan Memory'
        : 'Saran Memory Baru';

    return Container(
      constraints: const BoxConstraints(maxWidth: 290),
      margin: const EdgeInsets.only(top: 5, bottom: 10),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFFEFF6FB),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: isConflict
              ? Colors.orange.shade300
              : isDuplicate
              ? Colors.green.shade300
              : const Color(0xFF354064),
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                isDuplicate
                    ? Icons.check_circle_outline_rounded
                    : isConflict
                    ? Icons.warning_amber_rounded
                    : Icons.psychology_alt_rounded,
                color: isConflict ? Colors.orange.shade800 : primaryColor,
                size: 21,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  title,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.bold,
                    color: textColor,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 12),

          if (isUpdate) ...[
            Text(
              isConflict
                  ? 'Informasi lama yang bertentangan'
                  : 'Memory saat ini',
              style: const TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: Color(0xFF657182),
              ),
            ),
            const SizedBox(height: 5),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: const Color(0xFF222947),
                borderRadius: BorderRadius.circular(10),
              ),
              child: Text(
                previousContent,
                style: const TextStyle(
                  fontSize: 12,
                  height: 1.5,
                  color: Color(0xFF657182),
                ),
              ),
            ),
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 8),
              child: Icon(
                Icons.arrow_downward_rounded,
                color: primaryColor,
                size: 19,
              ),
            ),
            Text(
              isConflict ? 'Usulan penggantian' : 'Usulan pembaruan',
              style: const TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.bold,
                color: textColor,
              ),
            ),
            const SizedBox(height: 5),
          ],

          Text(
            content,
            style: const TextStyle(fontSize: 13, height: 1.5, color: textColor),
          ),

          if (reason.isNotEmpty) ...[
            const SizedBox(height: 9),
            Text(
              reason,
              style: const TextStyle(
                fontSize: 11,
                fontStyle: FontStyle.italic,
                color: Color(0xFF657182),
              ),
            ),
          ],

          const SizedBox(height: 9),
          Text(
            'Kategori: ${labels[category] ?? 'Lainnya'}',
            style: const TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w600,
              color: Color(0xFF526477),
            ),
          ),

          if (isDuplicate) ...[
            const SizedBox(height: 10),
            const Text(
              'Tidak ada memory baru yang dibuat.',
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: Color(0xFF526477),
              ),
            ),
          ] else if (action == 'create' || isUpdate) ...[
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: message.isSavingMemory
                        ? null
                        : () => _rejectMemorySuggestion(message),
                    child: const Text('Tolak'),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: FilledButton(
                    onPressed: message.isSavingMemory
                        ? null
                        : () => _approveMemorySuggestion(message),
                    style: FilledButton.styleFrom(
                      backgroundColor: isConflict
                          ? Colors.orange.shade800
                          : primaryColor,
                    ),
                    child: message.isSavingMemory
                        ? const SizedBox(
                            width: 16,
                            height: 16,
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
                            style: const TextStyle(fontSize: 12),
                          ),
                  ),
                ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  Future<void> _openDocumentManager() async {
    await Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => const DocumentPage()),
    );
  }

  Future<void> _openSavedDocumentPicker() async {
    final selected = await Navigator.push<List<Map<String, dynamic>>>(
      context,
      MaterialPageRoute(
        builder: (_) => const DocumentPage(selectionMode: true),
      ),
    );

    if (!mounted || selected == null || selected.isEmpty) return;

    setState(() {
      final merged = <String, Map<String, dynamic>>{};

      for (final document in _selectedChatDocuments) {
        final id = document['id']?.toString() ?? '';
        if (id.isNotEmpty) merged[id] = document;
      }

      for (final document in selected) {
        final id = document['id']?.toString() ?? '';
        if (id.isNotEmpty) merged[id] = document;
      }

      _selectedChatDocuments
        ..clear()
        ..addAll(merged.values.take(5));
    });

    if (selected.length + _selectedChatDocuments.length > 5) {
      _showChatAttachmentMessage('Maksimal 5 dokumen dapat dilampirkan.');
    }
  }

  void _showAttachmentMenu() {
    showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) {
        return SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              ListTile(
                leading: const Icon(
                  Icons.folder_open_rounded,
                  color: primaryColor,
                ),
                title: const Text('Pilih dokumen tersimpan'),
                subtitle: const Text('Lampirkan maksimal 5 dokumen siap pakai'),
                onTap: () {
                  Navigator.pop(sheetContext);
                  _openSavedDocumentPicker();
                },
              ),
              ListTile(
                leading: const Icon(
                  Icons.upload_file_rounded,
                  color: primaryColor,
                ),
                title: const Text('Upload dokumen baru'),
                subtitle: const Text('Buka Document Manager'),
                onTap: () {
                  Navigator.pop(sheetContext);
                  _openDocumentManager();
                },
              ),
              const SizedBox(height: 8),
            ],
          ),
        );
      },
    );
  }

  Widget _buildComposer() {
    return Container(
      margin: const EdgeInsets.fromLTRB(16, 8, 16, 8),
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
      decoration: BoxDecoration(
        color: const Color(0xFF222947),
        borderRadius: BorderRadius.circular(24),
        border: Border.all(color: const Color(0xFF9B78F5).withValues(alpha: 0.75), width: 1.2),
        boxShadow: [
          BoxShadow(
            color: const Color(0xFF8B5CF6).withValues(alpha: 0.12),
            blurRadius: 18,
            offset: const Offset(0, 4),
          ),
        ],
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (_selectedChatDocuments.isNotEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 6, 4, 8),
              child: Wrap(
                spacing: 6,
                runSpacing: 6,
                children: _selectedChatDocuments.map((document) {
                  final id = document['id']?.toString() ?? '';
                  final name =
                      document['original_filename']?.toString() ?? 'Dokumen';

                  return InputChip(
                    avatar: const Icon(
                      Icons.insert_drive_file_outlined,
                      size: 17,
                    ),
                    label: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 145),
                      child: Text(
                        name,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    onDeleted: _isSending
                        ? null
                        : () {
                            setState(() {
                              _selectedChatDocuments.removeWhere(
                                (item) => item['id']?.toString() == id,
                              );
                            });
                          },
                  );
                }).toList(),
              ),
            ),
          Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              IconButton(
                onPressed: _isSending ? null : _showAttachmentMenu,
                icon: const Icon(Icons.add_rounded),
                color: primaryColor,
                tooltip: 'Lampirkan dokumen',
              ),
              Expanded(
                child: TextField(
                  controller: _controller,
                  minLines: 1,
                  maxLines: 4,
                  textCapitalization: TextCapitalization.sentences,
                  onSubmitted: (_) => _sendMessage(),
                  style: const TextStyle(color: textColor, fontSize: 14),
                  decoration: const InputDecoration(
                    hintText: 'Tanyakan apa pun ke LifeMate...',
                    hintStyle: TextStyle(
                      color: Color(0xFFAAB3CC),
                      fontSize: 13,
                    ),
                    border: InputBorder.none,
                  ),
                ),
              ),
              const SizedBox(width: 6),
              if (MediaQuery.viewInsetsOf(context).bottom > 0) ...[
                const SizedBox(width: 2),
                IconButton(
                  tooltip: 'Tutup keyboard',
                  onPressed: () => FocusScope.of(context).unfocus(),
                  constraints: const BoxConstraints.tightFor(
                    width: 36,
                    height: 36,
                  ),
                  padding: EdgeInsets.zero,
                  visualDensity: VisualDensity.compact,
                  iconSize: 20,
                  icon: const Icon(Icons.keyboard_hide_rounded),
                  color: const Color(0xFFA6AEC5),
                ),
              ],
              Container(
                decoration: const BoxDecoration(
                  color: primaryColor,
                  shape: BoxShape.circle,
                ),
                child: IconButton(
                  onPressed: _isSending ? null : _sendMessage,
                  icon: _isSending
                      ? const SizedBox(
                          width: 19,
                          height: 19,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: Colors.white,
                          ),
                        )
                      : const Icon(
                          Icons.arrow_upward_rounded,
                          color: Colors.white,
                          size: 21,
                        ),
                  tooltip: 'Kirim pesan',
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
  Widget _buildSelectedTab() {
    switch (_selectedTab) {
      case 1:
        return _buildTabPlaceholder(
          icon: Icons.calendar_month_rounded,
          title: 'Jadwal Kita',
          description: 'Jadwal yang disimpan melalui chat LifeMate maupun yang kamu tambahkan sendiri akan tampil di sini.',
          action: 'Halaman jadwal disiapkan pada tahap berikutnya.',
        );
      case 2:
        return _buildTabPlaceholder(
          icon: Icons.sticky_note_2_rounded,
          title: 'Catatan Kita',
          description: 'Catatan dan checklist yang kamu simpan melalui chat LifeMate maupun secara manual akan tampil di sini.',
          action: 'Halaman catatan disiapkan pada tahap berikutnya.',
        );
      case 3:
        return const DocumentPage();
      case 4:
        return _buildTabPlaceholder(
          icon: Icons.person_rounded,
          title: 'Profil',
          description: 'Pengaturan akun, preferensi aplikasi, dan akses Memory Manager akan tersedia di sini.',
          action: 'Halaman profil disiapkan pada tahap berikutnya.',
          trailing: true,
        );
      default:
        return const SizedBox.shrink();
    }
  }

  Widget _buildTabPlaceholder({
    required IconData icon,
    required String title,
    required String description,
    required String action,
    bool trailing = false,
  }) {
    return Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(28),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 76,
              height: 76,
              decoration: BoxDecoration(
                color: primaryColor.withValues(alpha: 0.16),
                borderRadius: BorderRadius.circular(24),
              ),
              child: Icon(icon, color: const Color(0xFFB9A2FF), size: 36),
            ),
            const SizedBox(height: 20),
            Text(title, style: const TextStyle(color: textColor, fontSize: 23, fontWeight: FontWeight.bold)),
            const SizedBox(height: 10),
            Text(description, textAlign: TextAlign.center, style: const TextStyle(color: Color(0xFF9AA3B8), height: 1.5, fontSize: 13)),
            const SizedBox(height: 18),
            Text(action, textAlign: TextAlign.center, style: const TextStyle(color: Color(0xFFB9A2FF), fontSize: 12)),
            if (trailing) ...[
              const SizedBox(height: 22),
              OutlinedButton.icon(
                onPressed: () => Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const MemoryPage())),
                icon: const Icon(Icons.psychology_alt_rounded),
                label: const Text('Buka Memory Manager'),
              ),
            ],
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: _selectedTab == 0 ? SafeArea(
        child: Column(
          children: [
            Padding(
              padding: EdgeInsets.fromLTRB(
                MediaQuery.sizeOf(context).width < 390 ? 12 : 20,
                MediaQuery.sizeOf(context).width < 390 ? 10 : 15,
                MediaQuery.sizeOf(context).width < 390 ? 12 : 20,
                MediaQuery.sizeOf(context).width < 390 ? 10 : 15,
              ),
              child: Row(
                children: [
                  if (!_isHome)
                    IconButton(
                      tooltip: 'Kembali ke beranda',
                      onPressed: _isSending || _isLoadingHistory
                          ? null
                          : () => setState(() => _isHome = true),
                      constraints: BoxConstraints.tightFor(
                        width: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                        height: MediaQuery.sizeOf(context).width < 390
                            ? 36
                            : 48,
                      ),
                      padding: EdgeInsets.zero,
                      visualDensity: VisualDensity.compact,
                      iconSize: 21,
                      icon: const Icon(Icons.arrow_back_rounded),
                      color: primaryColor,
                    ),
                  Container(
                    height: MediaQuery.sizeOf(context).width < 390 ? 40 : 43,
                    width: MediaQuery.sizeOf(context).width < 390 ? 40 : 43,
                    decoration: BoxDecoration(
                      color: const Color(0xFF8B5CF6).withValues(alpha: 0.18),
                      borderRadius: BorderRadius.circular(14),
                    ),
                    child: const Icon(
                      Icons.auto_awesome_rounded,
                      color: primaryColor,
                      size: 23,
                    ),
                  ),
                  SizedBox(
                    width: MediaQuery.sizeOf(context).width < 390 ? 8 : 12,
                  ),
                  Expanded(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        const Text(
                          'LifeMate',
                          maxLines: 1,
                          softWrap: false,
                          overflow: TextOverflow.ellipsis,
                          style: TextStyle(
                            fontWeight: FontWeight.bold,
                            fontSize: 19,
                            color: textColor,
                          ),
                        ),
                        if (MediaQuery.sizeOf(context).width >= 390)
                          const Text(
                            'Your Personal AI Assistant',
                            maxLines: 1,
                            softWrap: false,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 11,
                              color: Color(0xFF8993A2),
                            ),
                          ),
                      ],
                    ),
                  ),
                  IconButton(
                    onPressed: _showChatHistory,
                    tooltip: 'Riwayat chat',
                    constraints: BoxConstraints.tightFor(
                      width: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                      height: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                    ),
                    padding: EdgeInsets.zero,
                    visualDensity: VisualDensity.compact,
                    iconSize: 21,
                    icon: const Icon(Icons.history_rounded),
                    color: const Color(0xFFA6AEC5),
                  ),
                  IconButton(
                    tooltip: 'Memory Manager',
                    onPressed: () {
                      Navigator.of(context).push(
                        MaterialPageRoute<void>(
                          builder: (_) => const MemoryPage(),
                        ),
                      );
                    },
                    constraints: BoxConstraints.tightFor(
                      width: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                      height: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                    ),
                    padding: EdgeInsets.zero,
                    visualDensity: VisualDensity.compact,
                    iconSize: 21,
                    icon: const Icon(Icons.psychology_alt_outlined),
                    color: const Color(0xFFA6AEC5),
                  ),
                  IconButton(
                    onPressed: () => _showComingSoon('Pengaturan'),
                    constraints: BoxConstraints.tightFor(
                      width: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                      height: MediaQuery.sizeOf(context).width < 390 ? 36 : 48,
                    ),
                    padding: EdgeInsets.zero,
                    visualDensity: VisualDensity.compact,
                    iconSize: 21,
                    icon: const Icon(Icons.settings_outlined),
                    color: mutedTextColor,
                  ),
                ],
              ),
            ),
            const Divider(height: 1, color: Color(0xFF252D49)),

            Expanded(
              child: _isHome
                  ? _buildWelcome()
                  : _messages.isEmpty
                  ? _buildWelcome()
                  : ListView.builder(
                      controller: _scrollController,
                      padding: const EdgeInsets.fromLTRB(16, 18, 16, 18),
                      itemCount: _messages.length + (_isSending ? 1 : 0),
                      itemBuilder: (context, index) {
                        if (index < _messages.length) {
                          return _buildMessage(_messages[index]);
                        }

                        return _buildTypingIndicator();
                      },
                    ),
            ),

            GestureDetector(
              onTap: _checkBackend,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Container(
                      width: 7,
                      height: 7,
                      decoration: BoxDecoration(
                        color: _isCheckingBackend
                            ? Colors.orange
                            : _backendConnected
                            ? Colors.green
                            : Colors.red,
                        shape: BoxShape.circle,
                      ),
                    ),
                    const SizedBox(width: 7),
                    Text(
                      _isCheckingBackend
                          ? 'Menghubungkan backend...'
                          : _backendConnected
                          ? 'Backend terhubung'
                          : 'Backend belum terhubung',
                      style: TextStyle(
                        fontSize: 10,
                        color: _isCheckingBackend
                            ? Colors.orange
                            : _backendConnected
                            ? Colors.green
                            : Colors.red,
                      ),
                    ),
                    if (!_backendConnected && !_isCheckingBackend)
                      const Padding(
                        padding: EdgeInsets.only(left: 5),
                        child: Icon(Icons.refresh, size: 12, color: Colors.red),
                      ),
                  ],
                ),
              ),
            ),
            if (!_isHome) _buildComposer(),
          ],
        ),
      ) : SafeArea(child: _buildSelectedTab()),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selectedTab,
        onDestinationSelected: (index) {
          setState(() {
            _selectedTab = index;
            if (index == 0 && _messages.isEmpty) _isHome = true;
          });
        },
        destinations: const [
          NavigationDestination(icon: Icon(Icons.home_outlined), selectedIcon: Icon(Icons.home_rounded), label: 'Beranda'),
          NavigationDestination(icon: Icon(Icons.calendar_month_outlined), selectedIcon: Icon(Icons.calendar_month_rounded), label: 'Jadwal'),
          NavigationDestination(icon: Icon(Icons.sticky_note_2_outlined), selectedIcon: Icon(Icons.sticky_note_2_rounded), label: 'Catatan'),
          NavigationDestination(icon: Icon(Icons.folder_outlined), selectedIcon: Icon(Icons.folder_rounded), label: 'Dokumen'),
          NavigationDestination(icon: Icon(Icons.person_outline_rounded), selectedIcon: Icon(Icons.person_rounded), label: 'Profil'),
        ],
      ),
    );
  }
}

class ChatMessage {
  final String text;
  final bool isUser;
  final Map<String, dynamic>? memorySuggestion;
  final List<Map<String, dynamic>> attachments;

  bool memoryHandled = false;
  bool isSavingMemory = false;

  ChatMessage({
    required this.text,
    required this.isUser,
    this.memorySuggestion,
    this.attachments = const [],
  });
}
