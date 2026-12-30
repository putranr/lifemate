import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lifemate/main.dart';
import 'package:shared_preferences_platform_interface/in_memory_shared_preferences_async.dart';
import 'package:shared_preferences_platform_interface/shared_preferences_async_platform_interface.dart';

void main() {
  testWidgets('LifeMate home displays welcome and quick actions', (
    WidgetTester tester,
  ) async {
    SharedPreferencesAsyncPlatform.instance =
        InMemorySharedPreferencesAsync.empty();

    await tester.pumpWidget(const MaterialApp(home: ChatPage()));

    expect(find.text('LifeMate'), findsOneWidget);
    expect(find.text('Ada yang bisa LifeMate bantu hari ini?'), findsOneWidget);

    expect(find.text('Buat Jadwal'), findsOneWidget);
    expect(find.text('Tulis Catatan'), findsOneWidget);
    expect(find.text('Analisis Dokumen'), findsOneWidget);
    expect(find.text('Kelola Memori'), findsOneWidget);
  });
}
