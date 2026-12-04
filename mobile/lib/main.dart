import 'dart:async';

import 'local_engine.dart';
import 'chat_history.dart';

import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import 'dart:ui' as ui;

import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

const background = Color(0xff222831);
const accent = Color(0xff5d8cc2);
const userBubble = Color(0xff294461);
const botBubble = Color(0xff282f38);
const replyInk = Color(0xffe4e9f0);

MarkdownStyleSheet replyMarkdownStyle() => MarkdownStyleSheet(
  p: const TextStyle(color: replyInk, fontSize: 16, height: 1.45),
  a: const TextStyle(color: Color(0xffa9ccff)),
  strong: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold),
  em: const TextStyle(color: replyInk, fontStyle: FontStyle.italic),
  del: const TextStyle(color: replyInk, decoration: TextDecoration.lineThrough),
  h1: const TextStyle(
    color: Colors.white,
    fontSize: 24,
    fontWeight: FontWeight.bold,
  ),
  h2: const TextStyle(
    color: Colors.white,
    fontSize: 21,
    fontWeight: FontWeight.bold,
  ),
  h3: const TextStyle(
    color: Colors.white,
    fontSize: 19,
    fontWeight: FontWeight.bold,
  ),
  h4: const TextStyle(
    color: Colors.white,
    fontSize: 17,
    fontWeight: FontWeight.bold,
  ),
  h5: const TextStyle(
    color: Colors.white,
    fontSize: 16,
    fontWeight: FontWeight.bold,
  ),
  h6: const TextStyle(
    color: Colors.white,
    fontSize: 16,
    fontWeight: FontWeight.bold,
  ),
  listBullet: const TextStyle(color: replyInk, fontSize: 16),
  tableHead: const TextStyle(color: Colors.white, fontWeight: FontWeight.bold),
  tableBody: const TextStyle(color: replyInk),
  tableBorder: TableBorder.all(color: const Color(0xff536275)),
  code: const TextStyle(
    color: Color(0xffc0ddff),
    fontFamily: 'monospace',
    fontSize: 14,
  ),
  codeblockDecoration: BoxDecoration(
    color: background,
    borderRadius: BorderRadius.circular(8),
  ),
  blockquote: const TextStyle(color: replyInk),
  blockquoteDecoration: const BoxDecoration(
    color: background,
    border: Border(left: BorderSide(color: accent, width: 3)),
  ),
  checkbox: const TextStyle(color: accent),
);

void main() => runApp(const StoneBotApp());

class StoneBotApp extends StatelessWidget {
  const StoneBotApp({super.key, this.animateMascot = true, this.engine});
  final bool animateMascot;
  final ChatEngine? engine;
  @override
  Widget build(BuildContext context) => MaterialApp(
    debugShowCheckedModeBanner: false,
    title: 'StoneBot',
    theme: ThemeData(
      useMaterial3: true,
      brightness: Brightness.dark,
      scaffoldBackgroundColor: background,
      colorScheme: ColorScheme.fromSeed(
        seedColor: accent,
        brightness: Brightness.dark,
        surface: background,
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: background,
        surfaceTintColor: Colors.transparent,
      ),
    ),
    home: Home(animateMascot: animateMascot, engine: engine),
  );
}

enum RobotState {
  idle(0, 6, 110, 'Reposo'),
  walkRight(1, 8, 110, 'Caminar a la derecha'),
  walkLeft(2, 8, 110, 'Caminar a la izquierda'),
  greeting(3, 4, 175, 'Saludar'),
  happy(4, 5, 125, 'Contento'),
  sad(5, 8, 145, 'Triste'),
  surprised(6, 6, 145, 'Sorprendido'),
  loading(7, 6, 170, 'Cargando'),
  sleeping(8, 3, 200, 'Dormido'),
  attentive(9, 8, 115, 'Atento'),
  lookRight(9, 8, 115, 'Mirar a la derecha'),
  lookLeft(10, 8, 115, 'Mirar a la izquierda');

  const RobotState(this.row, this.frames, this.ms, this.label);
  final int row, frames, ms;
  final String label;
}

class Mascot extends StatefulWidget {
  const Mascot({
    super.key,
    required this.state,
    this.size = 150,
    this.animate = true,
  });
  final RobotState state;
  final double size;
  final bool animate;
  @override
  State<Mascot> createState() => _MascotState();
}

class _MascotState extends State<Mascot> {
  ui.Image? sheet;
  Timer? timer;
  int frame = 0;
  @override
  void initState() {
    super.initState();
    load();
    restart();
  }

  Future<void> load() async {
    final data = await rootBundle.load('assets/stonebot-sprites.png');
    final codec = await ui.instantiateImageCodec(
      data.buffer.asUint8List(data.offsetInBytes, data.lengthInBytes),
    );
    final image = (await codec.getNextFrame()).image;
    codec.dispose();
    if (!mounted) {
      image.dispose();
      return;
    }
    setState(() => sheet = image);
  }

  void restart() {
    timer?.cancel();
    frame = 0;
    if (widget.animate) {
      timer = Timer.periodic(Duration(milliseconds: widget.state.ms), (_) {
        if (mounted) setState(() => frame = (frame + 1) % widget.state.frames);
      });
    }
  }

  @override
  void didUpdateWidget(Mascot oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.state != widget.state ||
        oldWidget.animate != widget.animate) {
      restart();
    }
  }

  @override
  void dispose() {
    timer?.cancel();
    sheet?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Semantics(
    label: 'Mascota StoneBot: ${widget.state.label}',
    child: SizedBox(
      width: widget.size,
      height: widget.size * 208 / 192,
      child: sheet == null
          ? const Center(child: Icon(Icons.smart_toy_outlined, size: 48))
          : CustomPaint(
              painter: SpritePainter(sheet!, widget.state.row, frame),
            ),
    ),
  );
}

class SpritePainter extends CustomPainter {
  SpritePainter(this.sheet, this.row, this.frame);
  final ui.Image sheet;
  final int row, frame;
  @override
  void paint(Canvas canvas, Size size) => canvas.drawImageRect(
    sheet,
    Rect.fromLTWH(frame * 192.0, row * 208.0, 192, 208),
    Offset.zero & size,
    Paint()..filterQuality = FilterQuality.none,
  );
  @override
  bool shouldRepaint(SpritePainter oldDelegate) =>
      oldDelegate.frame != frame ||
      oldDelegate.row != row ||
      oldDelegate.sheet != sheet;
}

class Home extends StatefulWidget {
  const Home({super.key, required this.animateMascot, this.engine});
  final bool animateMascot;
  final ChatEngine? engine;
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  final input = TextEditingController();
  final scroll = ScrollController();
  final drafts = <ChatMessage>[];
  final historyStore = HistoryStore();
  List<SavedChat> history = [];
  String? chatId;
  bool historyLoading = true, historyFailed = false;
  String? historyError;
  bool needsDownload = false;

  @override
  void initState() {
    super.initState();
    loadHistory();
  }

  Future<void> loadHistory() async {
    try {
      final saved = await historyStore.load();
      if (mounted) {
        setState(() {
          history = saved;
          historyLoading = false;
          historyFailed = false;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          historyLoading = false;
          historyFailed = true;
          historyError = 'No se pudo leer el historial. No se sobrescribirá.';
        });
      }
    }
    if (mounted) await prepare();
  }

  Future<void> persistCurrent() async {
    if (historyLoading || historyFailed || drafts.isEmpty) return;
    chatId ??= DateTime.now().microsecondsSinceEpoch.toString();
    final id = chatId!;
    final snapshot = drafts.where((m) => m.text.isNotEmpty).toList();
    final updated = [
      SavedChat(id: id, updated: DateTime.now(), messages: snapshot),
      ...history.where((c) => c.id != id),
    ];
    try {
      await historyStore.save(updated);
      if (mounted) {
        setState(() {
          history = updated;
          historyError = null;
        });
      }
    } catch (_) {
      if (mounted) {
        setState(() {
          history = updated;
          historyError = 'No se pudo guardar el historial. Intenta nuevamente.';
        });
      }
    }
  }

  Future<void> openChat(SavedChat saved) async {
    if (busy || historyLoading) return;
    var switched = false;
    Navigator.of(context).pop();
    setState(() => busy = true);
    try {
      await engine.reset();
      if (!mounted) return;
      setState(() {
        drafts
          ..clear()
          ..addAll(saved.messages);
        chatId = saved.id;
        input.clear();
        page = 0;
        ready = false;
        needsDownload = false;
        pose = RobotState.idle;
        status = 'Abriendo conversación...';
      });
      switched = true;
      scrollToEnd();
    } catch (e) {
      if (mounted) setState(() => status = 'Error al abrir conversación: $e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (mounted && switched) await prepare();
  }

  Future<void> deleteChat(SavedChat saved) async {
    if (busy) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Eliminar conversación'),
        content: const Text(
          'Se borrará del historial de este dispositivo. Esta acción no se puede deshacer.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: const Text('Cancelar'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: const Text('Eliminar'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted || busy) return;
    final deletingActive = chatId == saved.id;
    var resetActive = false;
    setState(() => busy = true);
    try {
      final updated = history.where((c) => c.id != saved.id).toList();
      if (deletingActive) {
        await engine.reset();
        resetActive = true;
        if (mounted) setState(() => ready = false);
      }
      await historyStore.save(updated);
      if (!mounted) return;
      setState(() {
        history = updated;
        historyError = null;
        if (chatId == saved.id) {
          drafts.clear();
          chatId = null;
          input.clear();
          ready = false;
          pose = RobotState.greeting;
          status = 'Iniciando conversación...';
        }
      });
    } catch (_) {
      if (mounted) {
        setState(() => historyError = 'No se pudo eliminar la conversación.');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (mounted && resetActive) await prepare();
  }

  Widget historyDrawer() => Drawer(
    backgroundColor: background,
    child: SafeArea(
      child: Column(
        children: [
          const ListTile(
            title: Text(
              'Conversaciones',
              style: TextStyle(fontSize: 22, fontWeight: FontWeight.bold),
            ),
          ),
          ListTile(
            leading: const Icon(Icons.add_comment_outlined),
            title: const Text('Nueva conversación'),
            enabled: !busy,
            onTap: () {
              Navigator.of(context).pop();
              clearChat();
            },
          ),
          const Divider(),
          if (historyLoading) const LinearProgressIndicator(),
          if (historyError != null)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Text(historyError!),
            ),
          if (!historyLoading && history.isEmpty)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('Aún no hay conversaciones guardadas.'),
            ),
          Expanded(
            child: ListView.builder(
              itemCount: history.length,
              itemBuilder: (ctx, index) {
                final saved = history[index];
                final date = saved.updated.toLocal();
                return ListTile(
                  enabled: !busy && !historyFailed,
                  selected: saved.id == chatId,
                  leading: const Icon(Icons.chat_bubble_outline),
                  title: Text(
                    saved.title,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Text('${date.day}/${date.month}/${date.year}'),
                  onTap: () => openChat(saved),
                  trailing: IconButton(
                    tooltip: 'Eliminar conversación',
                    onPressed: busy || historyFailed
                        ? null
                        : () => deleteChat(saved),
                    icon: const Icon(Icons.delete_outline),
                  ),
                );
              },
            ),
          ),
          const Padding(
            padding: EdgeInsets.all(16),
            child: Text(
              'Guardado en este dispositivo',
              style: TextStyle(color: Colors.white60),
            ),
          ),
        ],
      ),
    ),
  );
  late final ChatEngine engine = widget.engine ?? LocalGemmaEngine();
  bool busy = false, ready = false;
  String status = 'Gemma 4 E2B aún no está cargado.';
  Future<void> prepare({bool allowDownload = false}) async {
    if (busy || ready || historyLoading) return;
    setState(() {
      busy = true;
      needsDownload = false;
      pose = RobotState.loading;
    });
    try {
      await engine.prepare(
        (value) {
          if (mounted) setState(() => status = value);
        },
        history: List.of(drafts),
        allowDownload: allowDownload,
      );
      if (mounted) {
        setState(() {
          ready = true;
          pose = RobotState.happy;
        });
      }
    } on ModelDownloadRequired {
      if (mounted) {
        setState(() {
          needsDownload = true;
          status = 'Gemma 4 E2B no está instalado.';
          pose = RobotState.idle;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          status = 'Error al preparar IA: $e';
          pose = RobotState.sad;
        });
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  int page = 0;
  RobotState pose = RobotState.greeting;
  bool reducedMotion = false;
  @override
  void dispose() {
    input.dispose();
    scroll.dispose();
    super.dispose();
  }

  void scrollToEnd() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (scroll.hasClients) scroll.jumpTo(scroll.position.maxScrollExtent);
    });
  }

  Future<void> send() async {
    final message = input.text.trim();
    if (message.isEmpty || busy || !ready || historyLoading) return;
    setState(() {
      drafts.add((text: message, user: true));
      drafts.add((text: '', user: false));
      pose = RobotState.loading;
      busy = true;
      status = 'Generando respuesta local...';
    });
    input.clear();
    scrollToEnd();
    final reply = StringBuffer();
    try {
      await persistCurrent();
      await for (final token in engine.reply(message)) {
        if (!mounted) return;
        reply.write(token);
        setState(
          () =>
              drafts[drafts.length - 1] = (text: reply.toString(), user: false),
        );
        scrollToEnd();
      }
      if (mounted) {
        setState(() {
          status = reply.isEmpty
              ? 'El modelo no devolvió texto.'
              : 'Gemma 4 E2B · IA local lista';
          pose = reply.isEmpty ? RobotState.sad : RobotState.happy;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          status = 'Error de generación: $e';
          pose = RobotState.sad;
        });
      }
    } finally {
      if (mounted) {
        setState(() => drafts.removeWhere((m) => m.text.isEmpty));
        await persistCurrent();
        if (mounted) setState(() => busy = false);
      }
    }
  }

  Future<void> clearChat() async {
    if (busy || historyLoading) return;
    var switched = false;
    setState(() => busy = true);
    try {
      await engine.reset();
      if (mounted) {
        setState(() {
          drafts.clear();
          chatId = null;
          input.clear();
          pose = RobotState.greeting;
          page = 0;
          ready = false;
          needsDownload = false;
          status = 'Iniciando conversación...';
        });
        switched = true;
      }
    } catch (e) {
      if (mounted) setState(() => status = 'Error al reiniciar: $e');
    } finally {
      if (mounted) setState(() => busy = false);
    }
    if (mounted && switched) await prepare();
  }

  Widget panel(Widget child) => Card(
    color: botBubble,
    margin: const EdgeInsets.symmetric(vertical: 6),
    child: Padding(padding: const EdgeInsets.all(16), child: child),
  );
  Widget notice(String text) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      const Icon(Icons.info_outline, color: accent, size: 18),
      const SizedBox(width: 8),
      Expanded(
        child: Text(
          text,
          style: const TextStyle(color: Colors.white70, fontSize: 13),
        ),
      ),
    ],
  );
  Widget chat() => Column(
    children: [
      Expanded(
        child: ListView(
          controller: scroll,
          padding: const EdgeInsets.fromLTRB(18, 12, 18, 16),
          children: [
            if (drafts.isEmpty) ...[
              const SizedBox(height: 28),
              Center(
                child: Mascot(
                  state: pose,
                  animate: widget.animateMascot && !reducedMotion,
                  size: 152,
                ),
              ),
              const SizedBox(height: 12),
              const Center(
                child: Text(
                  'StoneBot',
                  style: TextStyle(
                    fontSize: 30,
                    fontWeight: FontWeight.w600,
                    letterSpacing: -1,
                  ),
                ),
              ),
              const SizedBox(height: 8),
              const Center(
                child: Text(
                  'Tu asistente personal',
                  style: TextStyle(color: Colors.white70, fontSize: 16),
                ),
              ),
              const SizedBox(height: 28),
              panel(
                Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    notice(status),
                    if (!ready && !busy && !historyLoading)
                      FilledButton(
                        onPressed: () => prepare(allowDownload: needsDownload),
                        child: Text(
                          needsDownload
                              ? 'Descargar modelo'
                              : 'Reintentar carga',
                        ),
                      ),
                    if (needsDownload)
                      const Text(
                        'Primera descarga: aproximadamente 2.6 GB. Después funciona sin internet.',
                      ),
                    if (busy || historyLoading) const LinearProgressIndicator(),
                  ],
                ),
              ),
            ],
            for (final message in drafts) ...[
              Align(
                alignment: message.user
                    ? Alignment.centerRight
                    : Alignment.centerLeft,
                child: Container(
                  constraints: BoxConstraints(
                    maxWidth: message.user ? 340 : 680,
                  ),
                  margin: const EdgeInsets.only(bottom: 10),
                  padding: const EdgeInsets.all(14),
                  decoration: BoxDecoration(
                    color: message.user ? userBubble : botBubble,
                    borderRadius: BorderRadius.circular(18),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      if (message.user || message.text.isEmpty)
                        Text(message.text.isEmpty ? '...' : message.text)
                      else
                        MarkdownBody(
                          data: message.text,
                          styleSheet: replyMarkdownStyle(),
                          selectable: !busy,
                          imageBuilder: (uri, title, alt) =>
                              Text(alt ?? 'Imagen'),
                        ),
                      const SizedBox(height: 6),
                      Text(
                        message.user ? 'Tú' : 'StoneBot · Gemma local',
                        style: const TextStyle(
                          color: Colors.white60,
                          fontSize: 11,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
      if (historyError != null)
        Padding(padding: const EdgeInsets.all(8), child: notice(historyError!)),
      if (drafts.isNotEmpty && !ready && !busy && !historyLoading)
        FilledButton(
          onPressed: () => prepare(allowDownload: needsDownload),
          child: Text(needsDownload ? 'Descargar modelo' : 'Reintentar carga'),
        ),
      if (drafts.isNotEmpty)
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 4),
          child: Row(
            children: [
              Mascot(
                state: pose,
                size: 42,
                animate: widget.animateMascot && !reducedMotion,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(status, style: const TextStyle(fontSize: 12)),
              ),
            ],
          ),
        ),
      SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(12, 6, 12, 10),
          child: Container(
            padding: const EdgeInsets.fromLTRB(12, 4, 6, 4),
            decoration: BoxDecoration(
              color: botBubble,
              border: Border.all(color: accent.withValues(alpha: .55)),
              borderRadius: BorderRadius.circular(22),
            ),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.end,
              children: [
                Expanded(
                  child: TextField(
                    controller: input,
                    textCapitalization: TextCapitalization.sentences,
                    minLines: 1,
                    maxLines: 4,
                    onChanged: (text) {
                      if (drafts.isEmpty) {
                        setState(
                          () => pose = text.isEmpty
                              ? RobotState.idle
                              : RobotState.attentive,
                        );
                      }
                    },
                    decoration: const InputDecoration(
                      hintText: 'Escribe un mensaje...',
                      border: InputBorder.none,
                    ),
                  ),
                ),
                IconButton.filled(
                  onPressed: ready && !busy && !historyLoading ? send : null,
                  tooltip: 'Enviar mensaje',
                  icon: const Icon(Icons.arrow_upward),
                ),
              ],
            ),
          ),
        ),
      ),
    ],
  );
  Widget features(String title, String subtitle, IconData icon) => panel(
    Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, color: accent, size: 28),
        const SizedBox(width: 14),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: const TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 6),
              Text(subtitle, style: const TextStyle(color: Colors.white70)),
              const SizedBox(height: 12),
              const Text(
                'Integración pendiente',
                style: TextStyle(
                  color: accent,
                  fontSize: 12,
                  fontWeight: FontWeight.bold,
                ),
              ),
            ],
          ),
        ),
      ],
    ),
  );
  Widget memory() => ListView(
    padding: const EdgeInsets.all(18),
    children: [
      const Text(
        'Mi memoria',
        style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 8),
      const Text('StoneWave', style: TextStyle(color: Colors.white70)),
      const SizedBox(height: 16),
      features(
        'Recuerdos',
        'Aquí aparecerán los recuerdos reales obtenidos de StoneWave.',
        Icons.psychology_outlined,
      ),
      features(
        'Relaciones',
        'Visualización de las relaciones y cambios entre recuerdos.',
        Icons.hub_outlined,
      ),
      notice(
        'No se ha conectado ninguna base de datos ni se han importado recuerdos personales.',
      ),
    ],
  );
  Widget actions() => ListView(
    padding: const EdgeInsets.all(18),
    children: [
      const Text(
        'Actividad',
        style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 8),
      const Text('StoneAgent', style: TextStyle(color: Colors.white70)),
      const SizedBox(height: 16),
      features(
        'Acciones',
        'Aquí se mostrarán las acciones reales del agente y sus resultados.',
        Icons.bolt_outlined,
      ),
      features(
        'Permisos',
        'Las operaciones sensibles requerirán autorización.',
        Icons.verified_user_outlined,
      ),
      notice(
        'Todavía no hay conexión con el agente. No se ejecutan herramientas.',
      ),
    ],
  );
  Widget settings() => ListView(
    padding: const EdgeInsets.all(18),
    children: [
      const Text(
        'Configuración',
        style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 12),
      panel(
        Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Mascota original',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w600),
            ),
            Center(
              child: Mascot(
                state: pose,
                animate: widget.animateMascot && !reducedMotion,
              ),
            ),
            DropdownButtonFormField<RobotState>(
              initialValue: pose,
              decoration: const InputDecoration(labelText: 'Probar animación'),
              items: RobotState.values
                  .map((s) => DropdownMenuItem(value: s, child: Text(s.label)))
                  .toList(),
              onChanged: (s) {
                if (s != null) setState(() => pose = s);
              },
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Reducir movimiento'),
              value: reducedMotion,
              onChanged: (v) => setState(() => reducedMotion = v),
            ),
          ],
        ),
      ),
      panel(
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Text('Motor de IA · Gemma 4 E2B'),
            Text(status),
            if (!ready && !busy && !historyLoading)
              FilledButton(
                onPressed: () => prepare(allowDownload: needsDownload),
                child: Text(
                  needsDownload ? 'Descargar modelo' : 'Reintentar carga',
                ),
              ),
          ],
        ),
      ),
      const Text(
        'StoneBot Mobile · 0.2.4',
        style: TextStyle(color: Colors.white60),
      ),
    ],
  );
  @override
  Widget build(BuildContext context) => Scaffold(
    drawer: historyDrawer(),
    appBar: AppBar(
      title: Row(
        children: [
          Image.asset('assets/stonebot-icon.png', width: 30, height: 30),
          const SizedBox(width: 10),
          const Text('StoneBot'),
        ],
      ),
      actions: [
        if (page == 0)
          IconButton(
            onPressed: busy ? null : clearChat,
            tooltip: 'Nueva conversación',
            icon: const Icon(Icons.add_comment_outlined),
          ),
        IconButton(
          onPressed: () => setState(() => page = 3),
          tooltip: 'Configuración',
          icon: const Icon(Icons.settings_outlined),
        ),
      ],
    ),
    body: SafeArea(
      bottom: false,
      child: [chat, memory, actions, settings][page](),
    ),
    bottomNavigationBar: NavigationBar(
      backgroundColor: botBubble,
      selectedIndex: page,
      onDestinationSelected: (v) => setState(() => page = v),
      destinations: const [
        NavigationDestination(
          icon: Icon(Icons.chat_bubble_outline),
          label: 'Chat',
        ),
        NavigationDestination(
          icon: Icon(Icons.psychology_outlined),
          label: 'Memoria',
        ),
        NavigationDestination(
          icon: Icon(Icons.bolt_outlined),
          label: 'Actividad',
        ),
        NavigationDestination(
          icon: Icon(Icons.settings_outlined),
          label: 'Ajustes',
        ),
      ],
    ),
  );
}
