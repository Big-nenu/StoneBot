import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:stonebot_mobile/chat_history.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:material_ui/material_ui.dart';
import 'package:stonebot_mobile/main.dart';
import 'package:stonebot_mobile/local_engine.dart';

class FakeEngine implements ChatEngine {
  final prepared = <List<ChatMessage>>[];
  bool installed;
  FakeEngine({this.installed = true});
  @override
  Future<void> prepare(
    void Function(String) status, {
    List<ChatMessage> history = const [],
    bool allowDownload = false,
  }) async {
    if (!installed && !allowDownload) throw const ModelDownloadRequired();
    installed = true;
    prepared.add(List.of(history));
    status('Modelo de prueba listo');
  }

  @override
  Stream<String> reply(String message) async* {
    yield '**Respuesta** ';
    yield 'de prueba';
  }

  @override
  Future<void> reset() async {}
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));
  testWidgets('Chat prepares engine and displays streamed reply', (
    tester,
  ) async {
    final engine = FakeEngine();
    await tester.pumpWidget(StoneBotApp(animateMascot: false, engine: engine));
    await tester.pumpAndSettle();
    expect(engine.prepared.length, 1);
    expect(find.text('Descargar modelo'), findsNothing);
    await tester.enterText(find.byType(TextField), 'Hola StoneBot');
    await tester.tap(find.byTooltip('Enviar mensaje'));
    await tester.pumpAndSettle();
    expect(find.text('Hola StoneBot'), findsOneWidget);
    expect(find.byType(MarkdownBody), findsOneWidget);
    final styles = tester
        .widget<MarkdownBody>(find.byType(MarkdownBody))
        .styleSheet!;
    expect(styles.p!.color, replyInk);
    expect(styles.strong!.color, Colors.white);
    expect(styles.listBullet!.color, replyInk);
    expect(styles.p!.color!.computeLuminance(), greaterThan(0.7));
    expect(
      tester.widget<MarkdownBody>(find.byType(MarkdownBody)).data,
      '**Respuesta** de prueba',
    );
    await tester.tap(find.byTooltip('Nueva conversación'));
    await tester.pumpAndSettle();
    expect(find.text('Hola StoneBot'), findsNothing);
    expect(engine.prepared.length, 2);
    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    expect(find.text('Hola StoneBot'), findsOneWidget);
    await tester.tap(find.text('Hola StoneBot'));
    await tester.pumpAndSettle();
    expect(find.byType(MarkdownBody), findsOneWidget);
    expect(engine.prepared.last.length, 2);
    expect(
      tester.widget<TextField>(find.byType(TextField)).textCapitalization,
      TextCapitalization.sentences,
    );
    final saved = await HistoryStore().load();
    expect(saved.single.messages.length, 2);
    await tester.tap(find.byTooltip('Open navigation menu'));
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Eliminar conversación'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Eliminar'));
    await tester.pumpAndSettle();
    expect(await HistoryStore().load(), isEmpty);
  });
  testWidgets('Missing model asks before downloading', (tester) async {
    final engine = FakeEngine(installed: false);
    await tester.pumpWidget(StoneBotApp(animateMascot: false, engine: engine));
    await tester.pumpAndSettle();
    expect(engine.prepared, isEmpty);
    expect(find.text('Descargar modelo'), findsOneWidget);
    await tester.tap(find.text('Descargar modelo'));
    await tester.pumpAndSettle();
    expect(engine.prepared.length, 1);
    expect(find.text('Descargar modelo'), findsNothing);
  });
  testWidgets('Memory and actions explicitly remain disconnected', (
    tester,
  ) async {
    await tester.pumpWidget(
      StoneBotApp(animateMascot: false, engine: FakeEngine()),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Memoria'));
    await tester.pumpAndSettle();
    expect(find.text('StoneWave'), findsOneWidget);
    expect(find.text('Integración pendiente'), findsNWidgets(2));
    await tester.tap(find.text('Actividad'));
    await tester.pumpAndSettle();
    expect(find.text('StoneAgent'), findsOneWidget);
    expect(find.text('Integración pendiente'), findsNWidgets(2));
  });
}
