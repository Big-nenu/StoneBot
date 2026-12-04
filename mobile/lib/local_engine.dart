import 'chat_history.dart';

import 'package:flutter_edge_ai/flutter_edge_ai.dart';
import 'package:flutter_edge_ai_litertlm/flutter_edge_ai_litertlm.dart';

class ModelDownloadRequired implements Exception {
  const ModelDownloadRequired();
}

abstract class ChatEngine {
  Future<void> prepare(
    void Function(String) status, {
    List<ChatMessage> history = const [],
    bool allowDownload = false,
  });
  Stream<String> reply(String message);
  Future<void> reset();
}

class LocalGemmaEngine implements ChatEngine {
  bool _initialized = false;
  InferenceModel? _model;
  Stream<String> Function(String)? _reply;
  Future<void> Function()? _closeChat;

  @override
  Future<void> prepare(
    void Function(String) status, {
    List<ChatMessage> history = const [],
    bool allowDownload = false,
  }) async {
    if (!_initialized) {
      await FlutterEdgeAi.initialize(
        inferenceEngines: const [LiteRtLmEngine(backendFallback: false)],
      );
      _initialized = true;
    }
    status('Cargando Gemma 4 E2B en CPU...');
    if (_model == null) {
      try {
        _model = await FlutterEdgeAi.getActiveModel(
          maxTokens: 4096,
          preferredBackend: PreferredBackend.cpu,
        );
      } on NoActiveModelError {
        if (!allowDownload) throw const ModelDownloadRequired();
        status('Descargando Gemma 4 E2B (aprox. 2.6 GB)...');
        await FlutterEdgeAi.installModelFromCatalog(
              LiteRtLmModels.gemma4E2bIt.generic,
            )
            .withProgress((percent) => status('Descargando Gemma: $percent%'))
            .install();
        status('Cargando Gemma 4 E2B en CPU...');
        _model = await FlutterEdgeAi.getActiveModel(
          maxTokens: 4096,
          preferredBackend: PreferredBackend.cpu,
        );
      }
    }
    if (_reply == null) {
      final chat = await _model!.openChat(maxOutputTokens: 1024);
      try {
        // Replay only complete turns; the full transcript remains on disk.
        final complete = <Message>[];
        for (var i = 0; i + 1 < history.length; i++) {
          if (history[i].user &&
              !history[i + 1].user &&
              history[i + 1].text.isNotEmpty) {
            complete.add(Message.text(text: history[i].text, isUser: true));
            complete.add(
              Message.text(text: history[i + 1].text, isUser: false),
            );
            i++;
          }
        }
        if (complete.isNotEmpty) {
          await chat.clearHistory(replayHistory: complete);
        }
      } catch (_) {
        await chat.close();
        rethrow;
      }
      _closeChat = chat.close;
      _reply = (message) async* {
        await chat.addQueryChunk(Message.text(text: message, isUser: true));
        await for (final response in chat.generateChatResponseAsync()) {
          if (response is TextResponse) yield response.token;
        }
      };
    }
    status('Gemma 4 E2B · IA local lista');
  }

  @override
  Stream<String> reply(String message) => _reply!(message);

  @override
  Future<void> reset() async {
    final close = _closeChat;
    _reply = null;
    _closeChat = null;
    if (close != null) await close();
  }
}
