import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

typedef ChatMessage = ({String text, bool user});

class SavedChat {
  SavedChat({required this.id, required this.updated, required this.messages});
  final String id;
  final DateTime updated;
  final List<ChatMessage> messages;
  String get title {
    final first = messages
        .firstWhere(
          (m) => m.user,
          orElse: () => (text: 'Conversación', user: true),
        )
        .text;
    return first.replaceAll(RegExp(r'\s+'), ' ').trim();
  }

  Map<String, Object> toJson() => {
    'id': id,
    'updated': updated.toIso8601String(),
    'messages': messages.map((m) => {'text': m.text, 'user': m.user}).toList(),
  };
  factory SavedChat.fromJson(Map<String, dynamic> json) => SavedChat(
    id: json['id'] as String,
    updated: DateTime.parse(json['updated'] as String),
    messages: (json['messages'] as List)
        .map((m) => (text: m['text'] as String, user: m['user'] as bool))
        .toList(),
  );
}

class HistoryStore {
  static const key = 'stonebot.mobile.chats.v1';
  Future<List<SavedChat>> load() async {
    final prefs = await SharedPreferences.getInstance();
    final raw = prefs.getString(key);
    if (raw == null) return [];
    return (jsonDecode(raw) as List)
        .map((e) => SavedChat.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<void> save(List<SavedChat> chats) async {
    final prefs = await SharedPreferences.getInstance();
    if (!await prefs.setString(
      key,
      jsonEncode(chats.map((c) => c.toJson()).toList()),
    )) {
      throw StateError('No se pudo guardar el historial');
    }
  }
}
