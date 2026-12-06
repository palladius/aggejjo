import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:agj_voice/main.dart';

void main() {
  testWidgets('Aggejjo UI renders header, badge, and PTT mic', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const AggejjoApp());

    expect(find.text('Aggejjo'), findsOneWidget);
    expect(find.text('1 thread'), findsOneWidget);
    expect(find.byKey(const Key('ptt-mic-button')), findsOneWidget);
    expect(find.text('Chat #1'), findsOneWidget);
  });

  testWidgets('Thread creation via + button and voice shortcut works', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const AggejjoApp());

    await tester.tap(find.byKey(const Key('new-thread-btn')));
    await tester.pumpAndSettle();
    expect(find.text('2 threads'), findsOneWidget);
    expect(find.text('Chat #2'), findsOneWidget);

    // Use keyboard fallback for "aprimi 3 chat"
    await tester.tap(find.byKey(const Key('toggle-keyboard-btn')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('voice-fallback-input')),
      'aprimi 3 chat',
    );
    await tester.tap(find.byKey(const Key('send-text-btn')));
    await tester.pumpAndSettle();

    expect(find.text('5 threads'), findsOneWidget);
  });

  testWidgets('Jev traffic-light blocks > .env with safe alternative', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const AggejjoApp());

    await tester.tap(find.text('echo PROJECT_ID=xyz > .env'));
    await tester.pumpAndSettle();

    expect(find.text('⛔'), findsOneWidget);
    expect(find.text('Jev • Blocked'), findsOneWidget);
    expect(
      find.textContaining('Try safe alternative: echo PROJECT_ID=xyz >> .env'),
      findsOneWidget,
    );
  });

  testWidgets('Jev Risky >> .env supports Always allow memory', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const AggejjoApp());

    await tester.tap(find.byKey(const Key('toggle-keyboard-btn')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('voice-fallback-input')),
      'echo PROJECT_ID=xyz >> .env',
    );
    await tester.tap(find.byKey(const Key('send-text-btn')));
    await tester.pumpAndSettle();

    expect(find.text('Jev Gate: Risky Command'), findsOneWidget);
    expect(find.text('Allow once'), findsOneWidget);
    expect(find.text('Always allow'), findsOneWidget);
    expect(find.text('Deny'), findsOneWidget);

    await tester.tap(find.text('Always allow'));
    await tester.pumpAndSettle();

    expect(find.text('Always allowed'), findsOneWidget);

    // Second invocation should auto-approve without modal
    await tester.enterText(
      find.byKey(const Key('voice-fallback-input')),
      'echo FOO=bar >> .env',
    );
    await tester.tap(find.byKey(const Key('send-text-btn')));
    await tester.pumpAndSettle();

    expect(find.text('Jev Gate: Risky Command'), findsNothing);
    expect(find.textContaining('Auto-approved via ">> .env"'), findsOneWidget);
  });

  testWidgets('Jev Dangerous requires 2-step confirmation and no Always allow', (
    WidgetTester tester,
  ) async {
    await tester.pumpWidget(const AggejjoApp());

    await tester.tap(find.byKey(const Key('toggle-keyboard-btn')));
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('voice-fallback-input')),
      'cancella README.md',
    );
    await tester.tap(find.byKey(const Key('send-text-btn')));
    await tester.pumpAndSettle();

    expect(find.text('Jev Gate: Dangerous Action'), findsOneWidget);
    expect(find.text('Always allow'), findsNothing);

    await tester.tap(find.text('Allow'));
    await tester.pumpAndSettle();

    expect(find.text('Are you sure? Type README.md'), findsOneWidget);
  });
}
