import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:redclaw_file_tools/main.dart';

Map<String, dynamic> demoInventory({bool gnomeDetected = true}) {
  final managers = [
    {'id': 'nautilus', 'binary': 'nautilus', 'name': 'Nautilus', 'detected': true},
    {'id': 'dolphin', 'binary': 'dolphin', 'name': 'Dolphin', 'detected': true},
  ];
  final gnomeAddons = [
    {
      'id': 'markdown-sticky-notes',
      'name': 'Markdown Sticky Notes',
      'description': 'Create desktop sticky notes using Markdown.',
      'category': 'Notes',
      'kind': 'shell-extension',
      'repo': 'zonaro/markdown-sticky-notes',
      'ref': 'master',
      'uuid': 'notes@redclaw.com.br',
      'status': 'not_installed',
      'enabled': null,
      'requires_network': true,
      'privileged_step': false,
      'restart_hint': 'log_out',
    },
    {
      'id': 'web-search-provider',
      'name': 'Web Search Provider',
      'description': 'Add web search to the GNOME Shell.',
      'category': 'Search',
      'kind': 'search-provider',
      'repo': 'zonaro/gnome-web-search-provider',
      'ref': 'master',
      'uuid': null,
      'status': 'installed',
      'enabled': true,
      'requires_network': true,
      'privileged_step': true,
      'restart_hint': 'log_out',
    },
  ];
  return {
    'product': 'RedClaw Launcher',
    'file_managers': managers,
    'extensions': List.generate(30, (i) => {
      'id': 'tool-$i',
      'name': 'Tool $i',
      'category': 'Files',
      'compatibility': {
        'nautilus': {
          'status': 'not_installed',
          'recommendation': 'recommended',
          'support': 'full',
        },
        'dolphin': {
          'status': 'not_installed',
          'recommendation': 'optional',
          'support': 'partial',
        },
      },
    }),
    'gnome': {
      'detected': gnomeDetected,
      'missing': gnomeDetected ? <String>[] : ['gnome-shell'],
      'reason': gnomeDetected ? '' : 'gnome-shell was not found on PATH',
      'shell_version': '51.1',
      'addons': gnomeAddons,
    },
  };
}

void main() {
  for (final size in [
    const Size(320, 480),
    const Size(440, 650),
    const Size(800, 600),
    const Size(1280, 720),
  ]) {
    testWidgets('Responsive manager at ${size.width}x${size.height}',
        (tester) async {
      tester.view.devicePixelRatio = 1;
      tester.view.physicalSize = size;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(MaterialApp(
        home: ManagerHome(
          language: 'pt',
          onLanguageChange: (_) {},
          inventoryLoader: () async => demoInventory(),
        ),
      ));
      await tester.pumpAndSettle();

      expect(find.text('RedClaw Launcher').first, findsOneWidget);
      expect(find.byType(CustomScrollView), findsOneWidget);
      expect(find.text('Nautilus'), findsWidgets);
      expect(tester.takeException(), isNull);

      // Verify the catalog is actually scrollable on short and narrow windows.
      final vertical = find.byType(CustomScrollView);
      await tester.scrollUntilVisible(
        find.text('Tool 29'),
        240,
        scrollable: find.descendant(
          of: vertical,
          matching: find.byType(Scrollable),
        ).first,
      );
      await tester.pumpAndSettle();
      expect(find.text('Tool 29'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('Each detected manager has its own catalog status', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(920, 720);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(MaterialApp(
      home: ManagerHome(
        language: 'en',
        onLanguageChange: (_) {},
        inventoryLoader: () async => demoInventory(),
      ),
    ));
    await tester.pumpAndSettle();
    expect(find.textContaining('Full support'), findsWidgets);

    await tester.tap(find.text('Dolphin'));
    await tester.pumpAndSettle();
    expect(find.textContaining('Partial support'), findsWidgets);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Enabled state is independent for Nautilus and Dolphin', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1080, 700);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    final data = demoInventory();
    data['extensions'] = [
      {
        'id': 'file-tools',
        'name': 'File Tools',
        'category': 'Files',
        'compatibility': {
          'nautilus': {
            'status': 'disabled',
            'recommendation': 'recommended',
            'support': 'full',
          },
          'dolphin': {
            'status': 'installed',
            'recommendation': 'optional',
            'support': 'partial',
          },
        },
      },
    ];
    await tester.pumpWidget(MaterialApp(
      home: ManagerHome(
        language: 'en',
        onLanguageChange: (_) {},
        inventoryLoader: () async => data,
      ),
    ));
    await tester.pumpAndSettle();
    expect(find.text('Disabled'), findsOneWidget);
    expect(find.text('Enable'), findsOneWidget);
    expect(find.text('Uninstall'), findsOneWidget);

    await tester.tap(find.text('Dolphin'));
    await tester.pumpAndSettle();
    expect(find.text('Disabled'), findsNothing);
    expect(find.text('Disable'), findsOneWidget);
    expect(find.text('Uninstall'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('GNOME Extensions tab exists and switches', (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1280, 720);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(MaterialApp(
      home: ManagerHome(
        language: 'en',
        onLanguageChange: (_) {},
        inventoryLoader: () async => demoInventory(),
      ),
    ));
    await tester.pumpAndSettle();

    // Starts on File Tools tab (title shows file tools, gnome subtitle absent)
    expect(find.text('RedClaw Launcher').first, findsOneWidget);
    expect(find.textContaining('GNOME add-ons installed for your user'), findsNothing);

    // Switch to GNOME Extensions tab via the extension icon segment
    await tester.tap(find.byIcon(Icons.extension_outlined).last);
    await tester.pumpAndSettle();

    expect(find.text('GNOME Extensions').first, findsOneWidget);
    expect(find.textContaining('GNOME add-ons installed for your user'), findsOneWidget);
    expect(find.text('Markdown Sticky Notes'), findsOneWidget);
    expect(find.text('Web Search Provider'), findsOneWidget);
    expect(find.text('Ambiente GNOME válido detectado.'), findsNothing);
    expect(find.text('Valid GNOME environment detected.'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('GNOME buttons disabled when environment not detected',
      (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1280, 720);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(MaterialApp(
      home: ManagerHome(
        language: 'en',
        onLanguageChange: (_) {},
        inventoryLoader: () async => demoInventory(gnomeDetected: false),
      ),
    ));
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.extension_outlined).last);
    await tester.pumpAndSettle();

    expect(find.text('No valid GNOME environment detected.'), findsOneWidget);
    expect(find.textContaining('gnome-shell was not found on PATH'), findsOneWidget);

    // Install button must be disabled
    final installBtn = tester.widget<FilledButton>(
        find.byKey(const Key('gnome-install-markdown-sticky-notes')));
    expect(installBtn.onPressed, isNull);

    expect(tester.takeException(), isNull);
  });

  testWidgets('GNOME install enabled when environment detected',
      (tester) async {
    tester.view.devicePixelRatio = 1;
    tester.view.physicalSize = const Size(1280, 720);
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    await tester.pumpWidget(MaterialApp(
      home: ManagerHome(
        language: 'en',
        onLanguageChange: (_) {},
        inventoryLoader: () async => demoInventory(),
      ),
    ));
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.extension_outlined).last);
    await tester.pumpAndSettle();

    final installBtn = tester.widget<FilledButton>(
        find.byKey(const Key('gnome-install-markdown-sticky-notes')));
    expect(installBtn.onPressed, isNotNull);

    expect(tester.takeException(), isNull);
  });
}
