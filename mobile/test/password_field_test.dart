import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lifemate/widgets/password_field.dart';

void main() {
  testWidgets('password visibility toggles without clearing text', (
    WidgetTester tester,
  ) async {
    final controller = TextEditingController();
    addTearDown(controller.dispose);

    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: Column(
            children: [
              PasswordField(controller: controller),
              const PasswordField(labelText: 'Konfirmasi password'),
            ],
          ),
        ),
      ),
    );

    final fields = find.byType(EditableText);
    expect(fields, findsNWidgets(2));

    expect(tester.widget<EditableText>(fields.at(0)).obscureText, isTrue);
    expect(tester.widget<EditableText>(fields.at(1)).obscureText, isTrue);

    await tester.enterText(fields.at(0), 'LifeMate123!');
    expect(controller.text, 'LifeMate123!');

    await tester.tap(find.byIcon(Icons.visibility_outlined).first);
    await tester.pumpAndSettle();

    expect(tester.widget<EditableText>(fields.at(0)).obscureText, isFalse);
    expect(tester.widget<EditableText>(fields.at(1)).obscureText, isTrue);
    expect(controller.text, 'LifeMate123!');

    await tester.tap(find.byIcon(Icons.visibility_off_outlined).first);
    await tester.pumpAndSettle();

    expect(tester.widget<EditableText>(fields.at(0)).obscureText, isTrue);
    expect(tester.widget<EditableText>(fields.at(1)).obscureText, isTrue);
    expect(controller.text, 'LifeMate123!');
  });
}
