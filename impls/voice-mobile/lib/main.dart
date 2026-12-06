import 'package:flutter/material.dart';

void main() {
  runApp(const AggejjoApp());
}

class AggejjoApp extends StatelessWidget {
  const AggejjoApp({super.key});

  @override
  Widget build(BuildContext context) {
    const scaffoldBg = Color(0xFF0B1020);
    const cardBg = Color(0xFF131B33);
    const accentCyan = Color(0xFF38BDF8);

    return MaterialApp(
      title: 'Aggejjo',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        useMaterial3: true,
        scaffoldBackgroundColor: scaffoldBg,
        colorScheme: const ColorScheme.dark(
          primary: accentCyan,
          secondary: Color(0xFF818CF8),
          surface: cardBg,
          onSurface: Color(0xFFF1F5F9),
        ),
        cardColor: cardBg,
        appBarTheme: const AppBarTheme(
          backgroundColor: Color(0xFF0E152B),
          foregroundColor: Color(0xFFF8FAFC),
          elevation: 0,
        ),
      ),
      home: const AggejjoHomePage(),
    );
  }
}

enum JevLevel { safe, borderline, risky, dangerous, blocked }

class JevVerdict {
  const JevVerdict({
    required this.level,
    required this.label,
    required this.emoji,
    required this.command,
    required this.reason,
    this.prefixKey,
    this.targetFile,
    this.safeAlternative,
    this.simulatedOutput,
  });

  final JevLevel level;
  final String label;
  final String emoji;
  final String command;
  final String reason;
  final String? prefixKey;
  final String? targetFile;
  final String? safeAlternative;
  final String? simulatedOutput;
}

class JevClassifier {
  static final RegExp _overwriteEnvPattern = RegExp(r'(?<!>)>\s*\.env\b');
  static final RegExp _appendEnvPattern = RegExp(r'>>\s*\.env\b');
  static final RegExp _deletePattern = RegExp(
    r'^(?:rm(?:\s+-[rfiv]+)?|cancella|delete)\s+(.+)$',
    caseSensitive: false,
  );
  static final RegExp _spawnChatsPattern = RegExp(
    r'(?:aprimi|apri|open)\s+(\d+)\s+chat',
    caseSensitive: false,
  );

  static int? parseSpawnChatCount(String input) {
    final match = _spawnChatsPattern.firstMatch(input.trim());
    if (match == null) return null;
    final count = int.tryParse(match.group(1) ?? '');
    if (count == null || count < 1) return null;
    return count.clamp(1, 10);
  }

  static JevVerdict classify(String rawInput) {
    final cmd = rawInput.trim();
    final lower = cmd.toLowerCase();

    // ⛔ BLOCKED
    if (_overwriteEnvPattern.hasMatch(cmd)) {
      final safeAlt = cmd.replaceFirst(_overwriteEnvPattern, '>> .env');
      return JevVerdict(
        level: JevLevel.blocked,
        label: 'Blocked',
        emoji: '⛔',
        command: cmd,
        reason: 'Overwriting .env destroys existing secrets and variables.',
        safeAlternative: safeAlt,
      );
    }
    if (lower.contains('git reset --hard')) {
      return JevVerdict(
        level: JevLevel.blocked,
        label: 'Blocked',
        emoji: '⛔',
        command: cmd,
        reason: 'Hard reset permanently discards uncommitted local changes.',
        safeAlternative: 'git stash',
      );
    }

    // 🔴 DANGEROUS (2-step confirmation, NEVER Always Allow)
    final deleteMatch = _deletePattern.firstMatch(cmd);
    if (deleteMatch != null) {
      final target = deleteMatch.group(1)!.trim();
      return JevVerdict(
        level: JevLevel.dangerous,
        label: 'Dangerous',
        emoji: '🔴',
        command: cmd,
        targetFile: target,
        reason: 'Destructive file deletion requires 2-step confirmation.',
        simulatedOutput: 'Deleted $target (moved to Aggejjo recovery journal).',
      );
    }

    // 🟠 RISKY (Allow once / Always allow / Deny)
    if (_appendEnvPattern.hasMatch(cmd)) {
      return JevVerdict(
        level: JevLevel.risky,
        label: 'Risky',
        emoji: '🟠',
        command: cmd,
        prefixKey: '>> .env',
        reason: 'Appending to .env modifies runtime environment configuration.',
        simulatedOutput: 'Appended line safely to .env (backup verified).',
      );
    }
    if (lower.startsWith('uv add ') ||
        lower.startsWith('pip install ') ||
        lower.startsWith('npm install ')) {
      final prefix = lower.startsWith('uv add ')
          ? 'uv add'
          : lower.startsWith('pip install ')
          ? 'pip install'
          : 'npm install';
      return JevVerdict(
        level: JevLevel.risky,
        label: 'Risky',
        emoji: '🟠',
        command: cmd,
        prefixKey: prefix,
        reason: 'Installing external packages alters project dependencies.',
        simulatedOutput: 'Resolved & installed packages via $prefix.',
      );
    }

    // 🟡 BORDERLINE (runs immediately with warning pill)
    if (lower.contains('npm run build') ||
        lower.contains('flutter build') ||
        lower.startsWith('make')) {
      return JevVerdict(
        level: JevLevel.borderline,
        label: 'Borderline',
        emoji: '🟡',
        command: cmd,
        reason: 'Build task may consume significant CPU/disk resources.',
        simulatedOutput: 'Build completed in 2.4s (0 errors, 1 warning).',
      );
    }

    // 🟢 SAFE (runs immediately)
    if (lower == 'ls' || lower.startsWith('ls ')) {
      return JevVerdict(
        level: JevLevel.safe,
        label: 'Safe',
        emoji: '🟢',
        command: cmd,
        reason: 'Read-only directory listing.',
        simulatedOutput:
            'drwxr-xr-x  README.md\ndrwxr-xr-x  lib/\ndrwxr-xr-x  pubspec.yaml\n-rw-------  .env',
      );
    }
    if (lower.startsWith('crea ')) {
      final target = cmd.substring(5).trim();
      return JevVerdict(
        level: JevLevel.safe,
        label: 'Safe',
        emoji: '🟢',
        command: cmd,
        reason: 'Creating a new source file is non-destructive.',
        simulatedOutput: 'Created $target (42 bytes).',
      );
    }

    return JevVerdict(
      level: JevLevel.safe,
      label: 'Safe',
      emoji: '⚪',
      command: cmd,
      reason: 'Read-only or benign voice intent.',
      simulatedOutput: 'Executed "$cmd" cleanly.',
    );
  }
}

enum MessageRole { user, agent }

enum GateOutcome { executed, alwaysAllowed, denied, blocked }

class ChatMessage {
  ChatMessage({
    required this.id,
    required this.role,
    required this.text,
    required this.timestamp,
    this.verdict,
    this.outcome,
  });

  final String id;
  final MessageRole role;
  final String text;
  final DateTime timestamp;
  final JevVerdict? verdict;
  final GateOutcome? outcome;
}

class ChatThread {
  ChatThread({
    required this.id,
    required this.title,
    required this.messages,
  });

  final String id;
  final String title;
  final List<ChatMessage> messages;
}

class AggejjoHomePage extends StatefulWidget {
  const AggejjoHomePage({super.key});

  @override
  State<AggejjoHomePage> createState() => _AggejjoHomePageState();
}

class _AggejjoHomePageState extends State<AggejjoHomePage>
    with SingleTickerProviderStateMixin {
  static const List<String> _quickCommands = [
    'ls -al',
    'echo PROJECT_ID=xyz > .env',
    'echo PROJECT_ID=xyz >> .env',
    'cancella README.md',
    'aprimi 3 chat',
    'npm run build',
  ];

  final List<ChatThread> _threads = [];
  final Set<String> _alwaysAllowedPrefixes = {};
  final TextEditingController _textController = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  late final AnimationController _pulseController;
  int _activeThreadIndex = 0;
  int _threadCounter = 1;
  int _archivedCount = 0;
  bool _isListening = false;
  bool _showTextInput = false;

  ChatThread get _activeThread => _threads[_activeThreadIndex];

  @override
  void initState() {
    super.initState();
    _pulseController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1100),
    );
    _threads.add(
      ChatThread(
        id: 'thread-1',
        title: 'Chat #1',
        messages: [
          ChatMessage(
            id: 'welcome-1',
            role: MessageRole.agent,
            text:
                'Aggejjo v0.1 ready. Tap the mic or a quick voice chip below to test Jev Traffic-Light Gates and multi-thread commands.',
            timestamp: DateTime.now(),
          ),
        ],
      ),
    );
  }

  @override
  void dispose() {
    _pulseController.dispose();
    _textController.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  void _spawnThread({bool switchToNew = true}) {
    setState(() {
      _threadCounter++;
      _threads.add(
        ChatThread(
          id: 'thread-$_threadCounter',
          title: 'Chat #$_threadCounter',
          messages: [
            ChatMessage(
              id: 'welcome-$_threadCounter',
              role: MessageRole.agent,
              text: 'Fresh thread Chat #$_threadCounter ready for voice commands.',
              timestamp: DateTime.now(),
            ),
          ],
        ),
      );
      if (switchToNew) {
        _activeThreadIndex = _threads.length - 1;
      }
    });
  }

  void _archiveActiveThread() {
    setState(() {
      _archivedCount++;
      _threads.removeAt(_activeThreadIndex);
      if (_threads.isEmpty) {
        _threadCounter++;
        _threads.add(
          ChatThread(
            id: 'thread-$_threadCounter',
            title: 'Chat #$_threadCounter',
            messages: [
              ChatMessage(
                id: 'welcome-$_threadCounter',
                role: MessageRole.agent,
                text:
                    'Previous chat archived. Started fresh Chat #$_threadCounter.',
                timestamp: DateTime.now(),
              ),
            ],
          ),
        );
        _activeThreadIndex = 0;
      } else if (_activeThreadIndex >= _threads.length) {
        _activeThreadIndex = _threads.length - 1;
      }
    });
  }

  void _toggleListening() {
    setState(() {
      _isListening = !_isListening;
      if (_isListening) {
        _pulseController.repeat(reverse: true);
      } else {
        _pulseController.stop();
        _pulseController.reset();
      }
    });
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _handleVoiceCommand(String rawCommand) async {
    final trimmed = rawCommand.trim();
    if (trimmed.isEmpty) return;

    if (_isListening) {
      _toggleListening();
    }
    _textController.clear();

    setState(() {
      _activeThread.messages.add(
        ChatMessage(
          id: 'u-${DateTime.now().microsecondsSinceEpoch}',
          role: MessageRole.user,
          text: trimmed,
          timestamp: DateTime.now(),
        ),
      );
    });
    _scrollToBottom();

    // Check multi-thread voice shortcut ("aprimi 3 chat")
    final spawnCount = JevClassifier.parseSpawnChatCount(trimmed);
    if (spawnCount != null) {
      for (int i = 0; i < spawnCount; i++) {
        _spawnThread(switchToNew: false);
      }
      final verdict = JevVerdict(
        level: JevLevel.safe,
        label: 'Safe',
        emoji: '🟢',
        command: trimmed,
        reason: 'Multi-thread workspace expansion.',
        simulatedOutput:
            'Spawned $spawnCount new chat threads. Total active: ${_threads.length}.',
      );
      setState(() {
        _activeThread.messages.add(
          ChatMessage(
            id: 'a-${DateTime.now().microsecondsSinceEpoch}',
            role: MessageRole.agent,
            text: verdict.simulatedOutput!,
            timestamp: DateTime.now(),
            verdict: verdict,
            outcome: GateOutcome.executed,
          ),
        );
      });
      _scrollToBottom();
      return;
    }

    final verdict = JevClassifier.classify(trimmed);

    switch (verdict.level) {
      case JevLevel.safe:
      case JevLevel.borderline:
        setState(() {
          _activeThread.messages.add(
            ChatMessage(
              id: 'a-${DateTime.now().microsecondsSinceEpoch}',
              role: MessageRole.agent,
              text: verdict.simulatedOutput ?? 'Done.',
              timestamp: DateTime.now(),
              verdict: verdict,
              outcome: GateOutcome.executed,
            ),
          );
        });
        _scrollToBottom();
        break;

      case JevLevel.blocked:
        setState(() {
          _activeThread.messages.add(
            ChatMessage(
              id: 'a-${DateTime.now().microsecondsSinceEpoch}',
              role: MessageRole.agent,
              text: verdict.reason,
              timestamp: DateTime.now(),
              verdict: verdict,
              outcome: GateOutcome.blocked,
            ),
          );
        });
        _scrollToBottom();
        break;

      case JevLevel.risky:
        final prefix = verdict.prefixKey;
        if (prefix != null && _alwaysAllowedPrefixes.contains(prefix)) {
          setState(() {
            _activeThread.messages.add(
              ChatMessage(
                id: 'a-${DateTime.now().microsecondsSinceEpoch}',
                role: MessageRole.agent,
                text:
                    '${verdict.simulatedOutput} (Auto-approved via "$prefix")',
                timestamp: DateTime.now(),
                verdict: verdict,
                outcome: GateOutcome.alwaysAllowed,
              ),
            );
          });
          _scrollToBottom();
          return;
        }

        final decision = await _showRiskyModal(verdict);
        if (!mounted) return;
        if (decision == 'always' && prefix != null) {
          _alwaysAllowedPrefixes.add(prefix);
        }
        final allowed = decision == 'once' || decision == 'always';
        setState(() {
          _activeThread.messages.add(
            ChatMessage(
              id: 'a-${DateTime.now().microsecondsSinceEpoch}',
              role: MessageRole.agent,
              text: allowed
                  ? (verdict.simulatedOutput ?? 'Executed.')
                  : 'Command denied by user.',
              timestamp: DateTime.now(),
              verdict: verdict,
              outcome: decision == 'always'
                  ? GateOutcome.alwaysAllowed
                  : allowed
                  ? GateOutcome.executed
                  : GateOutcome.denied,
            ),
          );
        });
        _scrollToBottom();
        break;

      case JevLevel.dangerous:
        final confirmed = await _showDangerousTwoStepModal(verdict);
        if (!mounted) return;
        setState(() {
          _activeThread.messages.add(
            ChatMessage(
              id: 'a-${DateTime.now().microsecondsSinceEpoch}',
              role: MessageRole.agent,
              text: confirmed
                  ? (verdict.simulatedOutput ?? 'Executed.')
                  : 'Dangerous action cancelled.',
              timestamp: DateTime.now(),
              verdict: verdict,
              outcome: confirmed ? GateOutcome.executed : GateOutcome.denied,
            ),
          );
        });
        _scrollToBottom();
        break;
    }
  }

  Future<String?> _showRiskyModal(JevVerdict verdict) {
    return showModalBottomSheet<String>(
      context: context,
      backgroundColor: const Color(0xFF131B33),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(20, 16, 20, 24),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    const Text('🟠', style: TextStyle(fontSize: 22)),
                    const SizedBox(width: 10),
                    const Expanded(
                      child: Text(
                        'Jev Gate: Risky Command',
                        style: TextStyle(
                          fontSize: 18,
                          fontWeight: FontWeight.w700,
                          color: Color(0xFFFDBA74),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 12),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xFF0B1020),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(
                      color: const Color(0xFFF97316).withValues(alpha: 0.5),
                    ),
                  ),
                  child: Text(
                    verdict.command,
                    style: const TextStyle(
                      fontFamily: 'monospace',
                      fontSize: 14,
                      color: Colors.white,
                    ),
                  ),
                ),
                const SizedBox(height: 10),
                Text(
                  verdict.reason,
                  style: const TextStyle(color: Color(0xFFCBD5E1)),
                ),
                const SizedBox(height: 18),
                Wrap(
                  spacing: 10,
                  runSpacing: 10,
                  children: [
                    FilledButton(
                      onPressed: () => Navigator.of(ctx).pop('once'),
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFFF97316),
                        foregroundColor: Colors.black,
                      ),
                      child: const Text('Allow once'),
                    ),
                    OutlinedButton(
                      onPressed: () => Navigator.of(ctx).pop('always'),
                      style: OutlinedButton.styleFrom(
                        foregroundColor: const Color(0xFFFDBA74),
                        side: const BorderSide(color: Color(0xFFF97316)),
                      ),
                      child: const Text('Always allow'),
                    ),
                    TextButton(
                      onPressed: () => Navigator.of(ctx).pop('deny'),
                      style: TextButton.styleFrom(
                        foregroundColor: const Color(0xFF94A3B8),
                      ),
                      child: const Text('Deny'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Future<bool> _showDangerousTwoStepModal(JevVerdict verdict) async {
    final target = verdict.targetFile ?? 'target';
    final result = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xFF131B33),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) {
        var step = 1;
        final confirmController = TextEditingController();
        return StatefulBuilder(
          builder: (context, setModalState) {
            final matchesTarget = confirmController.text.trim() == target;
            return Padding(
              padding: EdgeInsets.fromLTRB(
                20,
                16,
                20,
                MediaQuery.of(context).viewInsets.bottom + 24,
              ),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      const Text('🔴', style: TextStyle(fontSize: 22)),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          step == 1
                              ? 'Jev Gate: Dangerous Action'
                              : 'Confirm Dangerous Action',
                          style: const TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w700,
                            color: Color(0xFFFCA5A5),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 12),
                  Container(
                    width: double.infinity,
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      color: const Color(0xFF0B1020),
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(
                        color: const Color(0xFFEF4444).withValues(alpha: 0.6),
                      ),
                    ),
                    child: Text(
                      verdict.command,
                      style: const TextStyle(
                        fontFamily: 'monospace',
                        fontSize: 14,
                        color: Colors.white,
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  if (step == 1) ...[
                    Text(
                      '${verdict.reason} "Always allow" is disabled for dangerous operations.',
                      style: const TextStyle(color: Color(0xFFCBD5E1)),
                    ),
                    const SizedBox(height: 18),
                    Row(
                      children: [
                        FilledButton(
                          onPressed: () => setModalState(() => step = 2),
                          style: FilledButton.styleFrom(
                            backgroundColor: const Color(0xFFEF4444),
                            foregroundColor: Colors.white,
                          ),
                          child: const Text('Allow'),
                        ),
                        const SizedBox(width: 12),
                        TextButton(
                          onPressed: () => Navigator.of(ctx).pop(false),
                          child: const Text('Deny'),
                        ),
                      ],
                    ),
                  ] else ...[
                    Text(
                      'Are you sure? Type $target',
                      style: const TextStyle(
                        color: Color(0xFFFCA5A5),
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                    const SizedBox(height: 10),
                    TextField(
                      controller: confirmController,
                      autofocus: true,
                      onChanged: (_) => setModalState(() {}),
                      decoration: InputDecoration(
                        hintText: target,
                        filled: true,
                        fillColor: const Color(0xFF0B1020),
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(12),
                        ),
                      ),
                    ),
                    const SizedBox(height: 14),
                    Row(
                      children: [
                        FilledButton(
                          onPressed: matchesTarget
                              ? () => Navigator.of(ctx).pop(true)
                              : null,
                          style: FilledButton.styleFrom(
                            backgroundColor: const Color(0xFFDC2626),
                            foregroundColor: Colors.white,
                          ),
                          child: const Text('Confirm Delete'),
                        ),
                        const SizedBox(width: 12),
                        TextButton(
                          onPressed: () => Navigator.of(ctx).pop(false),
                          child: const Text('Cancel'),
                        ),
                      ],
                    ),
                  ],
                ],
              ),
            );
          },
        );
      },
    );
    return result ?? false;
  }

  Color _colorForLevel(JevLevel level) {
    switch (level) {
      case JevLevel.safe:
        return const Color(0xFF22C55E);
      case JevLevel.borderline:
        return const Color(0xFFEAB308);
      case JevLevel.risky:
        return const Color(0xFFF97316);
      case JevLevel.dangerous:
        return const Color(0xFFEF4444);
      case JevLevel.blocked:
        return const Color(0xFFDC2626);
    }
  }

  @override
  Widget build(BuildContext context) {
    final activeThread = _activeThread;

    return Scaffold(
      appBar: AppBar(
        titleSpacing: 12,
        title: Row(
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(10),
              child: Image.asset(
                'assets/icon/agj_logo.png',
                width: 34,
                height: 34,
                fit: BoxFit.cover,
              ),
            ),
            const SizedBox(width: 10),
            const Text(
              'Aggejjo',
              style: TextStyle(
                fontWeight: FontWeight.w700,
                letterSpacing: 0.3,
              ),
            ),
            const SizedBox(width: 10),
            Container(
              key: const Key('thread-count-badge'),
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: const Color(0xFF38BDF8).withValues(alpha: 0.18),
                borderRadius: BorderRadius.circular(999),
                border: Border.all(
                  color: const Color(0xFF38BDF8).withValues(alpha: 0.45),
                ),
              ),
              child: Text(
                '${_threads.length} ${_threads.length == 1 ? 'thread' : 'threads'}',
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: Color(0xFF7DD3FC),
                ),
              ),
            ),
          ],
        ),
        actions: [
          if (_archivedCount > 0)
            Padding(
              padding: const EdgeInsets.only(right: 12),
              child: Center(
                child: Text(
                  '$_archivedCount archived',
                  style: const TextStyle(
                    fontSize: 12,
                    color: Color(0xFF94A3B8),
                  ),
                ),
              ),
            ),
        ],
      ),
      body: Column(
        children: [
          // Horizontal Multi-Thread Bar
          Container(
            height: 54,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
            decoration: const BoxDecoration(
              color: Color(0xFF0E152B),
              border: Border(
                bottom: BorderSide(color: Color(0xFF1E293B)),
              ),
            ),
            child: Row(
              children: [
                Expanded(
                  child: ListView.separated(
                    scrollDirection: Axis.horizontal,
                    itemCount: _threads.length,
                    separatorBuilder: (_, _) => const SizedBox(width: 8),
                    itemBuilder: (context, index) {
                      final thread = _threads[index];
                      final isActive = index == _activeThreadIndex;
                      return GestureDetector(
                        onTap: () => setState(() => _activeThreadIndex = index),
                        child: AnimatedContainer(
                          duration: const Duration(milliseconds: 160),
                          padding: const EdgeInsets.symmetric(
                            horizontal: 12,
                            vertical: 6,
                          ),
                          decoration: BoxDecoration(
                            color: isActive
                                ? const Color(0xFF1E2D52)
                                : const Color(0xFF131B33),
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(
                              color: isActive
                                  ? const Color(0xFF38BDF8)
                                  : const Color(0xFF253254),
                            ),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Text(
                                thread.title,
                                style: TextStyle(
                                  fontSize: 13,
                                  fontWeight: isActive
                                      ? FontWeight.w700
                                      : FontWeight.w500,
                                  color: isActive
                                      ? Colors.white
                                      : const Color(0xFF94A3B8),
                                ),
                              ),
                              if (isActive) ...[
                                const SizedBox(width: 6),
                                InkWell(
                                  key: const Key('archive-thread-btn'),
                                  onTap: _archiveActiveThread,
                                  borderRadius: BorderRadius.circular(8),
                                  child: const Padding(
                                    padding: EdgeInsets.all(2),
                                    child: Icon(
                                      Icons.archive_outlined,
                                      size: 16,
                                      color: Color(0xFF94A3B8),
                                    ),
                                  ),
                                ),
                              ],
                            ],
                          ),
                        ),
                      );
                    },
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filledTonal(
                  key: const Key('new-thread-btn'),
                  onPressed: () => _spawnThread(switchToNew: true),
                  tooltip: 'New thread',
                  style: IconButton.styleFrom(
                    backgroundColor: const Color(0xFF1E2D52),
                    foregroundColor: const Color(0xFF38BDF8),
                    minimumSize: const Size(36, 36),
                    padding: EdgeInsets.zero,
                  ),
                  icon: const Icon(Icons.add, size: 20),
                ),
              ],
            ),
          ),

          // Scrollable Chat Feed
          Expanded(
            child: ListView.builder(
              controller: _scrollController,
              padding: const EdgeInsets.fromLTRB(14, 14, 14, 16),
              itemCount: activeThread.messages.length,
              itemBuilder: (context, index) {
                final msg = activeThread.messages[index];
                return _buildMessageBubble(msg);
              },
            ),
          ),

          // Bottom Voice Dock
          _buildVoiceDock(),
        ],
      ),
    );
  }

  Widget _buildMessageBubble(ChatMessage msg) {
    final isUser = msg.role == MessageRole.user;
    if (isUser) {
      return Align(
        alignment: Alignment.centerRight,
        child: Container(
          margin: const EdgeInsets.only(bottom: 10, left: 48),
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
          decoration: BoxDecoration(
            color: const Color(0xFF1D4ED8),
            borderRadius: BorderRadius.circular(16),
          ),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Icon(Icons.mic, size: 15, color: Color(0xFFBFDBFE)),
              const SizedBox(width: 6),
              Flexible(
                child: Text(
                  msg.text,
                  style: const TextStyle(color: Colors.white, fontSize: 14),
                ),
              ),
            ],
          ),
        ),
      );
    }

    final verdict = msg.verdict;
    if (verdict == null) {
      return Align(
        alignment: Alignment.centerLeft,
        child: Container(
          margin: const EdgeInsets.only(bottom: 12, right: 32),
          padding: const EdgeInsets.all(14),
          decoration: BoxDecoration(
            color: const Color(0xFF131B33),
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: const Color(0xFF233052)),
          ),
          child: Text(
            msg.text,
            style: const TextStyle(color: Color(0xFFE2E8F0), height: 1.35),
          ),
        ),
      );
    }

    final accent = _colorForLevel(verdict.level);
    return Container(
      margin: const EdgeInsets.only(bottom: 12, right: 16),
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: const Color(0xFF131B33),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: accent.withValues(alpha: 0.65), width: 1.2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Text(verdict.emoji, style: const TextStyle(fontSize: 16)),
              const SizedBox(width: 6),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(
                  color: accent.withValues(alpha: 0.18),
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  'Jev • ${verdict.label}',
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    color: accent,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              if (verdict.level == JevLevel.borderline)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    color: const Color(0xFFEAB308).withValues(alpha: 0.16),
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: const Text(
                    'Caution',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: Color(0xFFFDE047),
                    ),
                  ),
                ),
              if (msg.outcome == GateOutcome.alwaysAllowed)
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    color: const Color(0xFF22C55E).withValues(alpha: 0.18),
                    borderRadius: BorderRadius.circular(999),
                  ),
                  child: const Text(
                    'Always allowed',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w600,
                      color: Color(0xFF86EFAC),
                    ),
                  ),
                ),
            ],
          ),
          const SizedBox(height: 8),
          Text(
            msg.text,
            style: const TextStyle(
              fontFamily: 'monospace',
              fontSize: 13,
              color: Color(0xFFE2E8F0),
              height: 1.35,
            ),
          ),
          if (verdict.safeAlternative != null) ...[
            const SizedBox(height: 10),
            InkWell(
              onTap: () => _handleVoiceCommand(verdict.safeAlternative!),
              borderRadius: BorderRadius.circular(10),
              child: Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 8,
                ),
                decoration: BoxDecoration(
                  color: const Color(0xFF0B1020),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(
                    color: const Color(0xFF38BDF8).withValues(alpha: 0.45),
                  ),
                ),
                child: Row(
                  children: [
                    const Icon(
                      Icons.lightbulb_outline,
                      size: 16,
                      color: Color(0xFF38BDF8),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        'Try safe alternative: ${verdict.safeAlternative}',
                        style: const TextStyle(
                          fontSize: 12,
                          color: Color(0xFF7DD3FC),
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildVoiceDock() {
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 16),
      decoration: const BoxDecoration(
        color: Color(0xFF0E152B),
        border: Border(top: BorderSide(color: Color(0xFF1E293B))),
      ),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            // Quick-test voice command chips
            SizedBox(
              height: 36,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: _quickCommands.length,
                separatorBuilder: (_, _) => const SizedBox(width: 8),
                itemBuilder: (context, index) {
                  final cmd = _quickCommands[index];
                  return ActionChip(
                    label: Text(
                      cmd,
                      style: const TextStyle(
                        fontSize: 12,
                        color: Color(0xFFE2E8F0),
                      ),
                    ),
                    backgroundColor: const Color(0xFF131B33),
                    side: const BorderSide(color: Color(0xFF28375E)),
                    onPressed: () => _handleVoiceCommand(cmd),
                  );
                },
              ),
            ),
            if (_showTextInput) ...[
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: TextField(
                      key: const Key('voice-fallback-input'),
                      controller: _textController,
                      onSubmitted: _handleVoiceCommand,
                      decoration: InputDecoration(
                        hintText: 'Type a voice command...',
                        isDense: true,
                        filled: true,
                        fillColor: const Color(0xFF131B33),
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(14),
                          borderSide: const BorderSide(
                            color: Color(0xFF28375E),
                          ),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    key: const Key('send-text-btn'),
                    onPressed: () => _handleVoiceCommand(_textController.text),
                    icon: const Icon(Icons.send_rounded),
                  ),
                ],
              ),
            ],
            const SizedBox(height: 12),
            Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                IconButton(
                  key: const Key('toggle-keyboard-btn'),
                  onPressed: () =>
                      setState(() => _showTextInput = !_showTextInput),
                  tooltip: 'Keyboard fallback',
                  icon: Icon(
                    _showTextInput ? Icons.keyboard_hide : Icons.keyboard,
                    color: const Color(0xFF94A3B8),
                  ),
                ),
                // Large glowing central Push-to-Talk Microphone button
                AnimatedBuilder(
                  animation: _pulseController,
                  builder: (context, child) {
                    final glow = _isListening
                        ? 14.0 + (_pulseController.value * 16.0)
                        : 10.0;
                    return GestureDetector(
                      key: const Key('ptt-mic-button'),
                      onTap: _toggleListening,
                      child: Container(
                        width: 68,
                        height: 68,
                        decoration: BoxDecoration(
                          shape: BoxShape.circle,
                          gradient: LinearGradient(
                            colors: _isListening
                                ? const [Color(0xFFEF4444), Color(0xFFF97316)]
                                : const [Color(0xFF38BDF8), Color(0xFF6366F1)],
                            begin: Alignment.topLeft,
                            end: Alignment.bottomRight,
                          ),
                          boxShadow: [
                            BoxShadow(
                              color:
                                  (_isListening
                                          ? const Color(0xFFEF4444)
                                          : const Color(0xFF38BDF8))
                                      .withValues(alpha: 0.55),
                              blurRadius: glow,
                              spreadRadius: _isListening ? 4 : 1,
                            ),
                          ],
                        ),
                        child: Icon(
                          _isListening ? Icons.graphic_eq : Icons.mic_rounded,
                          color: Colors.white,
                          size: 32,
                        ),
                      ),
                    );
                  },
                ),
                SizedBox(
                  width: 48,
                  child: Text(
                    _isListening ? 'LIVE' : 'PTT',
                    textAlign: TextAlign.center,
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      color: _isListening
                          ? const Color(0xFFFCA5A5)
                          : const Color(0xFF64748B),
                    ),
                  ),
                ),
              ],
            ),
            if (_isListening)
              const Padding(
                padding: EdgeInsets.only(top: 6),
                child: Text(
                  'Listening... tap mic to stop or pick a quick chip',
                  style: TextStyle(fontSize: 12, color: Color(0xFFFCA5A5)),
                ),
              ),
          ],
        ),
      ),
    );
  }
}
