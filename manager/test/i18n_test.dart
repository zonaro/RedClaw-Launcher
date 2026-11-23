import 'package:flutter_test/flutter_test.dart';
import 'package:redclaw_file_tools/i18n.dart';

void main() {
  const languages = ['pt', 'en', 'es', 'fr', 'de'];

  test('all core labels are available in five languages', () {
    for (final language in languages) {
      expect(tr('install', language), isNotEmpty);
      expect(tr('remove', language), isNotEmpty);
      expect(tr('dependency_plan', language), isNotEmpty);
      expect(tr('unsupported_desc', language), isNotEmpty);
    }
  });

  test('every label is translated in the five supported languages', () {
    for (final entry in translations.entries) {
      for (final language in languages) {
        final value = entry.value[language];
        expect(value, isNotNull, reason: '${entry.key} is missing $language');
        expect(value, isNotEmpty, reason: '${entry.key} is empty in $language');
      }
    }
  });

  test('the GNOME tab and its guard messages exist in five languages', () {
    const gnomeKeys = [
      'tab_file_tools',
      'tab_gnome',
      'gnome_subtitle',
      'gnome_detected',
      'gnome_not_detected',
      'gnome_unavailable_hint',
      'gnome_reason',
      'gnome_restart_hint',
      'gnome_kind_shell_extension',
      'gnome_kind_search_provider',
      'gnome_source',
      'gnome_ref',
      'gnome_checksum',
      'gnome_download_warning',
      'gnome_approve_download',
      'gnome_confirm_install',
      'gnome_confirm_remove',
      'gnome_uninstall_warning',
      'gnome_install_success',
      'gnome_uninstall_success',
      'gnome_enabled_success',
      'gnome_disabled_success',
    ];
    for (final key in gnomeKeys) {
      for (final language in languages) {
        expect(tr(key, language), isNot(key), reason: '$key missing $language');
      }
    }
    expect(tr('tab_gnome', 'pt'), 'GNOME Extensions');
    expect(tr('tab_gnome', 'de'), 'GNOME Extensions');
  });

  test('unknown languages fall back to English', () {
    expect(tr('install', 'zz'), 'Install');
  });
}
