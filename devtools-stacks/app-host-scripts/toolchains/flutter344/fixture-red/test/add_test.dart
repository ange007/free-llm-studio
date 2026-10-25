import 'package:flutter_test/flutter_test.dart';
import 'package:rig_fixture/main.dart';

void main() {
  test('fixture red: adds wrongly', () {
    expect(add(2, 2), 5);
  });

  test('fixture red: adds rightly', () {
    expect(add(2, 3), 5);
  });
}
