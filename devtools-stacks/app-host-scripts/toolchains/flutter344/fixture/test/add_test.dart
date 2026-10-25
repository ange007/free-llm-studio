import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:rig_fixture/main.dart';

void main() {
  test('fixture green: adds two numbers', () {
    expect(add(2, 3), 5);
  });

  testWidgets('fixture green: shows its text', (tester) async {
    await tester.pumpWidget(const MaterialApp(home: Text('rig fixture')));
    expect(find.text('rig fixture'), findsOneWidget);
  });
}
