import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';

import 'i18n.dart';
import 'host_process_environment.dart';

const appVersion = String.fromEnvironment('APP_VERSION', defaultValue: 'development');
const redClawRed = Color(0xFFBB283E);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const RedClawApp());
}

class RedClawApp extends StatefulWidget {
  const RedClawApp({super.key});

  @override
  State<RedClawApp> createState() => _RedClawAppState();
}

class _RedClawAppState extends State<RedClawApp> {
  late String language = () {
    final locale = Platform.localeName.split(RegExp('[-_.]')).first.toLowerCase();
    return languageNames.containsKey(locale) ? locale : 'en';
  }();

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'RedClaw Launcher',
      debugShowCheckedModeBanner: false,
      locale: Locale(language),
      supportedLocales: const [
        Locale('pt', 'BR'), Locale('en'), Locale('es'), Locale('fr'), Locale('de')
      ],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      themeMode: ThemeMode.system,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(seedColor: redClawRed),
        scaffoldBackgroundColor: const Color(0xFFF8F8FA),
      ),
      darkTheme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(
          seedColor: redClawRed, brightness: Brightness.dark,
        ),
      ),
      home: ManagerHome(
        language: language,
        onLanguageChange: (newLanguage) => setState(() => language = newLanguage),
      ),
    );
  }
}

class ManagerHome extends StatefulWidget {
  const ManagerHome({
    super.key,
    required this.language,
    required this.onLanguageChange,
    this.inventoryLoader,
  });

  final String language;
  final ValueChanged<String> onLanguageChange;
  /// Allows deterministic UI tests without a local Python backend.
  final Future<Map<String, dynamic>> Function()? inventoryLoader;

  @override
  State<ManagerHome> createState() => _ManagerHomeState();
}

class _ManagerHomeState extends State<ManagerHome> {
  Map<String, dynamic>? inventory;
  String? currentManager;
  String? error;
  String? busy;
  bool loading = true;
  String search = '';
  String filter = 'all';
  int _selectedTab = 0; // 0 = File Tools, 1 = GNOME Extensions
  String? _gnomeBusyAddonId;

  String t(String key) => tr(key, widget.language);

  String _backendPath() {
    final override = Platform.environment['REDCLAW_BACKEND'];
    if (override != null && File(override).existsSync()) return override;
    final wd = Directory.current.path;
    final candidates = [
      File('$wd/../backend/redclaw.py'),
      File('$wd/backend/redclaw.py'),
    ];
    for (final candidate in candidates) {
      if (candidate.existsSync()) return candidate.absolute.path;
    }
    throw StateError('Backend not found; REDCLAW_BACKEND is not configured.');
  }

  Future<Map<String, dynamic>> _cli(String command, [List<String> args = const []]) async {
    final result = await Process.run('python3', [
      _backendPath(), '--json', command, ...args,
    ],
      runInShell: false,
      // Never leak AppImage-packaged GTK/GLib into the host Python process.
      environment: hostProcessEnvironment(Platform.environment),
      includeParentEnvironment: false,
    );
    final output = result.stdout.toString().trim();
    Map<String, dynamic> data;
    try {
      data = Map<String, dynamic>.from(jsonDecode(output) as Map);
    } catch (_) {
      throw StateError('Invalid backend response: $output ${result.stderr}');
    }
    if (result.exitCode != 0 || data['ok'] == false) {
      throw StateError('${data['error'] ?? result.stderr}');
    }
    return data;
  }

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  String? _preferredManager(List<dynamic> managers) {
    final desktop = (Platform.environment['XDG_CURRENT_DESKTOP'] ?? '').toLowerCase();
    final choices = <String, String>{
      'kde': 'dolphin', 'plasma': 'dolphin', 'gnome': 'nautilus',
      'cinnamon': 'nemo', 'mate': 'caja', 'xfce': 'thunar',
      'lxqt': 'pcmanfm-qt',
    };
    for (final match in choices.entries) {
      if (desktop.contains(match.key) &&
          managers.any((fm) => fm['id'] == match.value && fm['detected'] == true)) {
        return match.value;
      }
    }
    return managers.isNotEmpty ? managers.first['id'] as String : null;
  }

  Future<void> _refresh() async {
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final data = widget.inventoryLoader != null
          ? await widget.inventoryLoader!()
          : await _cli('inventory');
      if (!mounted) return;
      final extLanguage = data['extension_language']?.toString();
      if (extLanguage != null && extLanguage != 'auto' &&
          languageNames.containsKey(extLanguage) &&
          extLanguage != widget.language) {
        widget.onLanguageChange(extLanguage);
      }
      final managers = data['file_managers'] as List<dynamic>? ?? [];
      setState(() {
        inventory = data;
        if (!managers.any((fm) => fm['id'] == currentManager)) {
          currentManager = _preferredManager(managers);
        }
        loading = false;
      });
    } catch (exception) {
      if (!mounted) return;
      setState(() {
        error = '$exception';
        loading = false;
      });
    }
  }

  void _message(String text) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(text), behavior: SnackBarBehavior.floating),
    );
  }

  Future<void> _change(Map<String, dynamic> entry, {required bool remove}) async {
    final manager = currentManager;
    if (manager == null || busy != null) return;
    final slug = entry['id'] as String;
    setState(() => busy = '$manager/$slug');
    try {
      var installDependencies = true;
      var approveExternal = false;
      Map<String, dynamic>? plan;
      if (!remove) {
        plan = await _cli('plan', ['--fm', manager, '--slug', slug]);
      }
      if (!mounted) return;
      final dependencyInfo = plan?['dependencies'] as Map<String, dynamic>? ?? {};
      final missing = List<String>.from(dependencyInfo['missing'] as List? ?? []);
      final packages = List<String>.from(dependencyInfo['packages'] as List? ?? []);
      final unresolved = List<String>.from(dependencyInfo['unresolved'] as List? ?? []);
      final externalTools = List<String>.from(
          dependencyInfo['external_tools'] as List? ?? []);
      final conflicts = List<String>.from(plan?['conflicts'] as List? ?? []);
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (dialogContext) => StatefulBuilder(
          builder: (context, updateDialog) => AlertDialog(
            title: Text(remove ? t('confirm_remove') : t('confirm_install')),
            content: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 470),
              child: SingleChildScrollView(
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text('${entry['name']} · $manager',
                        style: Theme.of(context).textTheme.titleMedium),
                    const SizedBox(height: 12),
                    Text(t('only_this_manager')),
                    if (remove) ...[
                      const SizedBox(height: 10),
                      Text(t('remove_warning')),
                    ] else ...[
                      const SizedBox(height: 14),
                      Text(t('dependency_plan'),
                          style: Theme.of(context).textTheme.titleMedium),
                      const SizedBox(height: 8),
                      Text(missing.isEmpty
                          ? t('no_deps')
                          : '${t('missing')}: ${missing.join(', ')}'),
                      if (packages.isNotEmpty) ...[
                        const SizedBox(height: 8),
                        Text('${t('packages')}: ${packages.join(', ')}'),
                      ],
                      if (unresolved.isNotEmpty) ...[
                        const SizedBox(height: 8),
                        Text('${t('missing')}: ${unresolved.join(', ')}',
                            style: TextStyle(color: Theme.of(context).colorScheme.error)),
                      ],
                      if (externalTools.isNotEmpty) ...[
                        const SizedBox(height: 14),
                        Text(t('external_tools'),
                            style: Theme.of(context).textTheme.titleSmall),
                        const SizedBox(height: 6),
                        SelectableText(externalTools.join(', ')),
                        const SizedBox(height: 8),
                        Text(t('ai_download_warning'),
                            style: Theme.of(context).textTheme.bodySmall),
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          value: approveExternal,
                          title: Text(t('approve_external_download')),
                          onChanged: (value) => updateDialog(
                            () => approveExternal = value ?? false,
                          ),
                        ),
                      ],
                      if (conflicts.isNotEmpty) ...[
                        const SizedBox(height: 8),
                        Text('${t('conflicts')}: ${conflicts.join(', ')}',
                            style: TextStyle(color: Theme.of(context).colorScheme.error)),
                        Text(t('remove_conflicts')),
                      ],
                      if (missing.isNotEmpty)
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          title: Text(t('install_deps')),
                          value: installDependencies,
                          onChanged: (value) => updateDialog(
                            () => installDependencies = value ?? true,
                          ),
                        ),
                      if (dependencyInfo['requires_admin'] == true)
                        Text(t('polkit'), style: Theme.of(context).textTheme.bodySmall),
                    ],
                  ],
                ),
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(dialogContext, false),
                child: Text(t('cancel')),
              ),
              FilledButton(
                onPressed: (!remove && (unresolved.isNotEmpty || conflicts.isNotEmpty ||
                    (externalTools.isNotEmpty && !approveExternal) ||
                    (missing.isNotEmpty && !installDependencies)))
                    ? null
                    : () => Navigator.pop(dialogContext, true),
                child: Text(remove ? t('remove') : t('confirm')),
              ),
            ],
          ),
        ),
      );
      if (confirmed != true) return;
      final args = ['--fm', manager, '--slug', slug, '--yes'];
      if (!remove && installDependencies) args.add('--install-deps');
      await _cli(remove ? 'uninstall' : 'install', args);
      _message('${t(remove ? 'removed_success' : 'installed_success')} ${t('manual_restart')}');
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  Future<void> _toggle(Map<String, dynamic> entry, {required bool enable}) async {
    final manager = currentManager;
    if (manager == null || busy != null) return;
    final slug = entry['id'] as String;
    setState(() => busy = '$manager/$slug');
    try {
      await _cli(enable ? 'enable' : 'disable',
          ['--fm', manager, '--slug', slug, '--yes']);
      _message('${t(enable ? 'enabled_success' : 'disabled_success')} ${t('manual_restart')}');
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  Future<void> _adoptLegacy(Map<String, dynamic> entry) async {
    if (busy != null || currentManager != 'nautilus') return;
    final slug = entry['id'] as String;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(t('legacy_import')),
        content: Text(t('legacy_import_warning')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false),
              child: Text(t('cancel'))),
          FilledButton(onPressed: () => Navigator.pop(context, true),
              child: Text(t('confirm'))),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => busy = 'nautilus/$slug');
    try {
      await _cli('adopt', ['--fm', 'nautilus', '--slug', slug, '--yes']);
      _message(t('legacy_imported'));
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  Future<void> _retireLegacyManager() async {
    if (busy != null) return;
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(t('legacy_remove')),
        content: Text(t('legacy_remove_warning')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false),
              child: Text(t('cancel'))),
          FilledButton(onPressed: () => Navigator.pop(context, true),
              child: Text(t('remove'))),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    setState(() => busy = 'legacy-manager');
    try {
      await _cli('retire-legacy-manager', ['--yes']);
      _message(t('legacy_removed'));
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() => busy = null);
    }
  }

  String _recommendation(Map<String, dynamic> fmInfo) {
    final state = fmInfo['recommendation']?.toString() ?? 'incompatible';
    return t(state);
  }

  IconData _managerIcon(String id) {
    if (id == 'dolphin') return Icons.view_column_outlined;
    if (id == 'nautilus') return Icons.folder_open_outlined;
    return Icons.folder_outlined;
  }

  Widget _extensionCard(Map<String, dynamic> entry) {
    final current = currentManager;
    final compatibility = Map<String, dynamic>.from(
      (entry['compatibility'] as Map?)?[current] as Map? ?? {},
    );
    final support = compatibility['support']?.toString() ?? 'unsupported';
    final status = compatibility['status']?.toString() ?? 'not_installed';
    final recommendation = compatibility['recommendation']?.toString() ?? 'incompatible';
    final isInstalled = status == 'installed';
    final legacyAdopted = compatibility['legacy_adopted'] == true;
    final isDisabled = status == 'disabled';
    final isManaged = isInstalled || isDisabled;
    final canManage = support != 'unsupported' && status != 'external' &&
        status != 'external_disabled' && status != 'modified' && current != null;
    final busyHere = busy == '$current/${entry['id']}';
    final explanation = switch (status) {
      'external' => t('external_desc'),
      'external_disabled' => t('legacy_disabled_desc'),
      'modified' => t('modified_desc'),
      _ when support == 'unsupported' => t('unsupported_desc'),
      _ when support == 'partial' => t('partial_desc'),
      _ when recommendation == 'redundant' => t('redundant_desc'),
      _ => t('full_desc'),
    };
    return Card(
      elevation: 0,
      margin: const EdgeInsets.only(bottom: 9),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Wrap(
            spacing: 9,
            runSpacing: 8,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              Text(entry['name'] as String,
                  style: Theme.of(context).textTheme.titleMedium),
              Chip(
                visualDensity: VisualDensity.compact,
                label: Text(_recommendation(compatibility)),
              ),
              if (isInstalled)
                Chip(
                  visualDensity: VisualDensity.compact,
                  avatar: const Icon(Icons.check_circle_outline, size: 16),
                  label: Text(t('installed')),
                ),
              if (status == 'external' || status == 'external_disabled' ||
                  status == 'modified' || isDisabled)
                Chip(label: Text(t(status)), visualDensity: VisualDensity.compact),
            ],
          ),
          const SizedBox(height: 5),
          Text('${entry['category']} · ${t(support == 'unsupported' ? 'unsupported' : support)}',
              style: Theme.of(context).textTheme.labelSmall),
          const SizedBox(height: 5),
          Text(explanation, style: Theme.of(context).textTheme.bodySmall),
          if ((status == 'external' || status == 'external_disabled') &&
              current == 'nautilus') ...[
            const SizedBox(height: 12),
            FilledButton.tonalIcon(
              onPressed: busy == null ? () => _adoptLegacy(entry) : null,
              icon: const Icon(Icons.file_download_outlined),
              label: Text(t('legacy_import')),
            ),
          ],
          if (legacyAdopted)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(t('legacy_adopted_desc'),
                  style: Theme.of(context).textTheme.bodySmall),
            ),
          if (canManage) ...[
            const SizedBox(height: 12),
            Wrap(spacing: 8, children: [
              if (!isDisabled && !(isInstalled && legacyAdopted))
                FilledButton.tonalIcon(
                  onPressed: busy == null ? () => _change(entry, remove: false) : null,
                  icon: busyHere
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : Icon(isInstalled ? Icons.system_update_alt : Icons.add_circle_outline),
                  label: Text(isInstalled ? t('update') : t('install')),
                ),
              if (isManaged)
                OutlinedButton.icon(
                  onPressed: busy == null ? () => _toggle(entry, enable: isDisabled) : null,
                  icon: Icon(isDisabled ? Icons.play_arrow_outlined : Icons.pause_circle_outline),
                  label: Text(t(isDisabled ? 'enable' : 'disable')),
                ),
              if (isManaged)
                OutlinedButton.icon(
                  onPressed: busy == null ? () => _change(entry, remove: true) : null,
                  icon: const Icon(Icons.delete_outline),
                  label: Text(t('remove')),
                ),
            ]),
          ],
        ]),
      ),
    );
  }

  // --- GNOME Extensions methods ---

  Map<String, dynamic>? _gnomeSection() {
    if (inventory == null) return null;
    return inventory!['gnome'] as Map<String, dynamic>?;
  }

  bool get _gnomeDetected => _gnomeSection()?['detected'] == true;

  List<Map<String, dynamic>> _gnomeAddons() {
    final gnome = _gnomeSection();
    if (gnome == null) return [];
    return List<Map<String, dynamic>>.from(
      (gnome['addons'] as List? ?? []).map((e) => Map<String, dynamic>.from(e)),
    );
  }

  Future<Map<String, dynamic>> _gnomePlan(String slug) async {
    return await _cli('gnome-plan', ['--slug', slug]);
  }

  Future<void> _gnomeInstall(String slug,
      {required bool approveDownload, required bool allowPrivileged}) async {
    final args = ['--slug', slug, '--yes'];
    if (approveDownload) args.add('--approve-download');
    if (allowPrivileged) args.add('--allow-privileged');
    await _cli('gnome-install', args);
  }

  Future<void> _gnomeUninstall(String slug, {required bool allowPrivileged}) async {
    final args = ['--slug', slug, '--yes'];
    if (allowPrivileged) args.add('--allow-privileged');
    await _cli('gnome-uninstall', args);
  }

  Future<void> _gnomeEnable(String slug) async {
    await _cli('gnome-enable', ['--slug', slug, '--yes']);
  }

  Future<void> _gnomeDisable(String slug) async {
    await _cli('gnome-disable', ['--slug', slug, '--yes']);
  }

  Future<void> _handleGnomeInstall(Map<String, dynamic> addon) async {
    if (!_gnomeDetected || busy != null) return;
    final slug = addon['id'] as String;
    setState(() {
      busy = 'gnome/$slug';
      _gnomeBusyAddonId = slug;
    });
    try {
      final plan = await _gnomePlan(slug);
      final privilegedRequired = plan['privileged_required'] == true;
      final downloadInfo = plan['download'] as Map<String, dynamic>?;

      bool approveDownload = false;
      bool allowPrivileged = false;
      bool confirmed = false;

      confirmed = await showDialog<bool>(
            context: context,
            builder: (dialogContext) => StatefulBuilder(
              builder: (context, updateDialog) => AlertDialog(
                title: Text(t('gnome_confirm_install')),
                content: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 470),
                  child: SingleChildScrollView(
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('${addon['name']}',
                            style: Theme.of(context).textTheme.titleMedium),
                        const SizedBox(height: 8),
                        Text('${t('gnome_source')}: ${addon['repo']}'),
                        Text('${t('gnome_ref')}: ${addon['ref']}'),
                        if (downloadInfo != null) ...[
                          const SizedBox(height: 8),
                          Text('${t('gnome_checksum')}: ${downloadInfo['checksum'] ?? 'unknown'}'),
                        ],
                        const SizedBox(height: 12),
                        Text(t('gnome_download_warning'),
                            style: Theme.of(context).textTheme.bodySmall),
                        CheckboxListTile(
                          contentPadding: EdgeInsets.zero,
                          controlAffinity: ListTileControlAffinity.leading,
                          value: approveDownload,
                          title: Text(t('gnome_approve_download')),
                          onChanged: (value) => updateDialog(
                            () => approveDownload = value ?? false,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
                actions: [
                  TextButton(
                    onPressed: () => Navigator.pop(dialogContext, false),
                    child: Text(t('cancel')),
                  ),
                  FilledButton(
                    onPressed: approveDownload ? () => Navigator.pop(dialogContext, true) : null,
                    child: Text(t('confirm')),
                  ),
                ],
              ),
            ),
          ) ??
          false;

      if (!confirmed || !mounted) return;

      if (privilegedRequired) {
        allowPrivileged = await showDialog<bool>(
              context: context,
              builder: (context) => AlertDialog(
                title: Text(t('gnome_confirm_install')),
                content: Text(t('polkit')),
                actions: [
                  TextButton(
                    onPressed: () => Navigator.pop(context, false),
                    child: Text(t('cancel')),
                  ),
                  FilledButton(
                    onPressed: () => Navigator.pop(context, true),
                    child: Text(t('confirm')),
                  ),
                ],
              ),
            ) ??
            false;
        if (!allowPrivileged || !mounted) return;
      }

      await _gnomeInstall(slug, approveDownload: approveDownload, allowPrivileged: allowPrivileged);
      _message(t('gnome_install_success'));
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() {
        busy = null;
        _gnomeBusyAddonId = null;
      });
    }
  }

  Future<void> _handleGnomeUninstall(Map<String, dynamic> addon) async {
    if (!_gnomeDetected || busy != null) return;
    final slug = addon['id'] as String;
    setState(() {
      busy = 'gnome/$slug';
      _gnomeBusyAddonId = slug;
    });
    try {
      final plan = await _gnomePlan(slug);
      final privilegedRequired = plan['privileged_required'] == true;

      bool allowPrivileged = false;

      final confirmed = await showDialog<bool>(
            context: context,
            builder: (context) => AlertDialog(
              title: Text(t('gnome_confirm_remove')),
              content: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('${addon['name']}',
                      style: Theme.of(context).textTheme.titleMedium),
                  const SizedBox(height: 12),
                  Text(t('gnome_uninstall_warning')),
                  if (privilegedRequired) ...[
                    const SizedBox(height: 12),
                    Text(t('polkit'), style: Theme.of(context).textTheme.bodySmall),
                  ],
                ],
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(context, false),
                  child: Text(t('cancel')),
                ),
                FilledButton(
                  onPressed: () => Navigator.pop(context, true),
                  child: Text(t('remove')),
                ),
              ],
            ),
          ) ??
          false;

      if (!confirmed || !mounted) return;

      if (privilegedRequired) {
        allowPrivileged = await showDialog<bool>(
              context: context,
              builder: (context) => AlertDialog(
                title: Text(t('gnome_confirm_remove')),
                content: Text(t('polkit')),
                actions: [
                  TextButton(
                    onPressed: () => Navigator.pop(context, false),
                    child: Text(t('cancel')),
                  ),
                  FilledButton(
                    onPressed: () => Navigator.pop(context, true),
                    child: Text(t('confirm')),
                  ),
                ],
              ),
            ) ??
            false;
        if (!allowPrivileged || !mounted) return;
      }

      await _gnomeUninstall(slug, allowPrivileged: allowPrivileged);
      _message(t('gnome_uninstall_success'));
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() {
        busy = null;
        _gnomeBusyAddonId = null;
      });
    }
  }

  Future<void> _handleGnomeEnable(Map<String, dynamic> addon) async {
    if (!_gnomeDetected || busy != null) return;
    final slug = addon['id'] as String;
    setState(() {
      busy = 'gnome/$slug';
      _gnomeBusyAddonId = slug;
    });
    try {
      await _gnomeEnable(slug);
      _message(t('gnome_enabled_success'));
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() {
        busy = null;
        _gnomeBusyAddonId = null;
      });
    }
  }

  Future<void> _handleGnomeDisable(Map<String, dynamic> addon) async {
    if (!_gnomeDetected || busy != null) return;
    final slug = addon['id'] as String;
    setState(() {
      busy = 'gnome/$slug';
      _gnomeBusyAddonId = slug;
    });
    try {
      await _gnomeDisable(slug);
      _message(t('gnome_disabled_success'));
      await _refresh();
    } catch (exception) {
      _message('${t('error')}: $exception');
    } finally {
      if (mounted) setState(() {
        busy = null;
        _gnomeBusyAddonId = null;
      });
    }
  }

  Widget _gnomeAddonCard(Map<String, dynamic> addon) {
    final status = addon['status']?.toString() ?? 'not_installed';
    final kind = addon['kind']?.toString() ?? 'shell-extension';
    final enabled = addon['enabled'] as bool?;
    final isManagedByUs = status == 'installed' || status == 'disabled';
    final isInstalled = status == 'installed';
    final isDisabled = status == 'disabled';
    final isExternal = status == 'external';
    final isModified = status == 'modified';
    final busyHere = _gnomeBusyAddonId == addon['id'];

    final canManage = _gnomeDetected && busy == null;
    final canEnableDisable = _gnomeDetected && busy == null && isManagedByUs;

    String statusLabel;
    switch (status) {
      case 'installed':
        statusLabel = t('installed');
        break;
      case 'not_installed':
        statusLabel = t('not_installed');
        break;
      case 'disabled':
        statusLabel = t('disabled');
        break;
      case 'external':
        statusLabel = t('external');
        break;
      case 'modified':
        statusLabel = t('modified');
        break;
      default:
        statusLabel = status;
    }

    String kindLabel = kind == 'search-provider'
        ? t('gnome_kind_search_provider')
        : t('gnome_kind_shell_extension');

    String? explanation;
    if (isExternal) {
      explanation = t('unsupported_desc');
    } else if (isModified) {
      explanation = t('modified_desc');
    }

    return Card(
      key: Key('gnome-addon-${addon['id']}'),
      elevation: 0,
      margin: const EdgeInsets.only(bottom: 9),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Wrap(
              spacing: 9,
              runSpacing: 8,
              crossAxisAlignment: WrapCrossAlignment.center,
              children: [
                Text(addon['name'] as String,
                    style: Theme.of(context).textTheme.titleMedium),
                Chip(
                  visualDensity: VisualDensity.compact,
                  label: Text(kindLabel),
                ),
                Chip(
                  visualDensity: VisualDensity.compact,
                  label: Text(statusLabel),
                ),
              ],
            ),
            const SizedBox(height: 5),
            Text(
              '${t('gnome_source')}: ${addon['repo']} · ${t('gnome_ref')}: ${addon['ref']}',
              style: Theme.of(context).textTheme.labelSmall,
            ),
            if (explanation != null) ...[
              const SizedBox(height: 5),
              Text(explanation, style: Theme.of(context).textTheme.bodySmall),
            ],
            if (addon['restart_hint'] != null) ...[
              const SizedBox(height: 5),
              Text(
                '${t('gnome_restart_hint')}: ${addon['restart_hint']}',
                style: Theme.of(context).textTheme.bodySmall,
              ),
            ],
            const SizedBox(height: 12),
            Wrap(spacing: 8, children: [
              if (!isInstalled && !isExternal && !isModified)
                FilledButton.tonalIcon(
                  key: Key('gnome-install-${addon['id']}'),
                  onPressed: canManage ? () => _handleGnomeInstall(addon) : null,
                  icon: busyHere
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.add_circle_outline),
                  label: Text(isInstalled ? t('update') : t('install')),
                ),
              if (isDisabled)
                OutlinedButton.icon(
                  key: Key('gnome-enable-${addon['id']}'),
                  onPressed: canEnableDisable ? () => _handleGnomeEnable(addon) : null,
                  icon: busyHere
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.play_arrow_outlined),
                  label: Text(t('enable')),
                ),
              if (isInstalled && enabled == true)
                OutlinedButton.icon(
                  key: Key('gnome-disable-${addon['id']}'),
                  onPressed: canEnableDisable ? () => _handleGnomeDisable(addon) : null,
                  icon: busyHere
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.pause_circle_outlined),
                  label: Text(t('disable')),
                ),
              if (isManagedByUs)
                OutlinedButton.icon(
                  key: Key('gnome-uninstall-${addon['id']}'),
                  onPressed: canManage ? () => _handleGnomeUninstall(addon) : null,
                  icon: busyHere
                      ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                      : const Icon(Icons.delete_outline),
                  label: Text(t('remove')),
                ),
            ]),
          ],
        ),
      ),
    );
  }

  Widget _buildGnomeTab() {
    final gnome = _gnomeSection();
    final addons = _gnomeAddons();
    final detected = _gnomeDetected;
    final reason = gnome?['reason']?.toString() ?? t('gnome_not_detected');
    final shellVersion = gnome?['shell_version']?.toString();

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 16),
        Text(t('gnome_subtitle'),
            style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 14),
        Card(
          key: const Key('gnome-banner'),
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (detected) ...[
                  Row(
                    children: [
                      Icon(Icons.check_circle_outline,
                          color: Theme.of(context).colorScheme.primary),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          t('gnome_detected'),
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                    ],
                  ),
                  if (shellVersion != null) ...[
                    const SizedBox(height: 8),
                    Text(
                      '${t('version')}: $shellVersion',
                      style: Theme.of(context).textTheme.bodyMedium,
                    ),
                  ],
                ] else ...[
                  Row(
                    children: [
                      Icon(Icons.warning_amber_outlined,
                          color: Theme.of(context).colorScheme.error),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          t('gnome_not_detected'),
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '${t('gnome_reason')}: $reason',
                    style: Theme.of(context).textTheme.bodyMedium,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    t('gnome_unavailable_hint'),
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ],
            ),
          ),
        ),
        const SizedBox(height: 16),
        if (addons.isEmpty)
          Center(child: Text(t('no_results')))
        else
          ...List.generate(addons.length, (index) => _gnomeAddonCard(addons[index])),
        const SizedBox(height: 20),
        Text(
          '${t('version')}: $appVersion  ·  ${t('runtime_note')}',
          style: Theme.of(context).textTheme.bodySmall,
          textAlign: TextAlign.center,
        ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final fms = List<Map<String, dynamic>>.from(
      (inventory?['file_managers'] as List? ?? []).map((item) => Map<String, dynamic>.from(item)),
    );
    final extensions = List<Map<String, dynamic>>.from(
      (inventory?['extensions'] as List? ?? []).map((item) => Map<String, dynamic>.from(item)),
    );
    final filtered = extensions.where((entry) {
      final label = (entry['name'] as String).toLowerCase();
      final id = (entry['id'] as String).toLowerCase();
      if (!label.contains(search.toLowerCase()) && !id.contains(search.toLowerCase())) {
        return false;
      }
      final info = (entry['compatibility'] as Map?)?[currentManager] as Map?;
      if (filter == 'installed') {
        return info?['status'] == 'installed' || info?['status'] == 'disabled';
      }
      if (filter == 'recommended') return info?['recommendation'] == 'recommended';
      return true;
    }).toList();
    const ranking = <String, int>{
      'recommended': 0, 'optional': 1, 'conditional': 2,
      'redundant': 3, 'incompatible': 4,
    };
    filtered.sort((a, b) {
      final left = ((a['compatibility'] as Map?)?[currentManager] as Map?)?['recommendation'];
      final right = ((b['compatibility'] as Map?)?[currentManager] as Map?)?['recommendation'];
      final order = (ranking[left] ?? 9).compareTo(ranking[right] ?? 9);
      return order != 0 ? order : (a['name'] as String).compareTo(b['name'] as String);
    });

    return Scaffold(
      appBar: AppBar(
        title: Row(children: [
          const Icon(Icons.folder_copy_outlined, color: redClawRed),
          const SizedBox(width: 10),
          Flexible(
            child: Text(
              _selectedTab == 0 ? t('tab_file_tools') : t('tab_gnome'),
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
            ),
          ),
        ]),
        actions: [
          IconButton(
            tooltip: t('refresh'),
            onPressed: busy == null ? _refresh : null,
            icon: const Icon(Icons.refresh),
          ),
          Padding(
            padding: const EdgeInsets.only(right: 14),
            child: DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                value: widget.language,
                isDense: true,
                selectedItemBuilder: (context) => languageNames.keys
                    .map((code) => Padding(
                          padding: const EdgeInsets.symmetric(horizontal: 2),
                          child: Text(code == 'pt' ? 'PT-BR' : code.toUpperCase()),
                        ))
                    .toList(),
                items: languageNames.entries.map((entry) => DropdownMenuItem(
                  value: entry.key,
                  child: Text(entry.value),
                )).toList(),
                onChanged: (value) async {
                  if (value == null) return;
                  try {
                    await _cli('language', ['--set', value]);
                    if (mounted) widget.onLanguageChange(value);
                  } catch (exception) {
                    _message('${t('error')}: $exception');
                  }
                },
              ),
            ),
          ),
        ],
      ),
      body: SafeArea(
        child: LayoutBuilder(
          builder: (context, viewport) {
            final contentWidth = viewport.maxWidth > 1100
                ? 1100.0 : viewport.maxWidth;
            final isWide = viewport.maxWidth > 600;
            final searchWidth = contentWidth < 390
                ? (contentWidth - 36).clamp(160.0, 320.0)
                : 320.0;

            Widget tabBody;
            if (_selectedTab == 0) {
              tabBody = _buildFileToolsTab(
                  context, contentWidth, searchWidth, fms, extensions, filtered);
            } else {
              tabBody = _buildGnomeTab();
            }

            return Align(
              alignment: Alignment.topCenter,
              child: SizedBox(
                width: contentWidth,
                height: viewport.maxHeight,
                child: Scrollbar(
                  child: CustomScrollView(
                    primary: true,
                    keyboardDismissBehavior:
                        ScrollViewKeyboardDismissBehavior.onDrag,
                    slivers: [
                      SliverToBoxAdapter(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            if (isWide) ...[
                              SizedBox(
                                height: 200,
                                child: NavigationRail(
                                  selectedIndex: _selectedTab,
                                  labelType: NavigationRailLabelType.all,
                                  groupAlignment: -0.9,
                                  onDestinationSelected: (index) =>
                                      setState(() => _selectedTab = index),
                                  destinations: [
                                    NavigationRailDestination(
                                      icon: const Icon(Icons.folder_outlined),
                                      selectedIcon:
                                          const Icon(Icons.folder_open),
                                      label: Text(t('tab_file_tools')),
                                    ),
                                    NavigationRailDestination(
                                      icon: const Icon(Icons.extension_outlined),
                                      selectedIcon: const Icon(Icons.extension),
                                      label: Text(t('tab_gnome')),
                                    ),
                                  ],
                                ),
                              ),
                              const VerticalDivider(thickness: 1, width: 1),
                            ] else ...[
                              SizedBox(
                                height: 56,
                                child: SegmentedButton<int>(
                                  selected: _selectedTab == 0
                                      ? const {0}
                                      : const {1},
                                  onSelectionChanged: (set) =>
                                      setState(() => _selectedTab = set.first),
                                  segments: [
                                    ButtonSegment(
                                      icon: const Icon(Icons.folder_outlined),
                                      label: Text(t('tab_file_tools')),
                                      value: 0,
                                    ),
                                    ButtonSegment(
                                      icon: const Icon(Icons.extension_outlined),
                                      label: Text(t('tab_gnome')),
                                      value: 1,
                                    ),
                                  ],
                                ),
                              ),
                            ],
                            const SizedBox(height: 16),
                            tabBody,
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            );
          },
        ),
      ),
    );
  }

  Widget _buildFileToolsTab(
      BuildContext context, double contentWidth, double searchWidth,
      List<Map<String, dynamic>> fms,
      List<Map<String, dynamic>> extensions,
      List<Map<String, dynamic>> filtered) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(t('subtitle'),
            style: Theme.of(context).textTheme.titleMedium),
        const SizedBox(height: 14),
        if (error != null) ...[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: SelectableText('${t('error')}: $error'),
            ),
          ),
          const SizedBox(height: 12),
        ],
        if (loading) ...[
          const LinearProgressIndicator(),
          const SizedBox(height: 12),
        ],
        if (inventory?['legacy_manager_present'] == true) ...[
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Wrap(
                spacing: 12, runSpacing: 8,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  const Icon(Icons.info_outline),
                  Text(t('legacy_present')),
                  OutlinedButton.icon(
                    onPressed: busy == null
                        ? _retireLegacyManager : null,
                    icon: const Icon(Icons.delete_outline),
                    label: Text(t('legacy_remove')),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
        ],
        if (!loading && fms.isEmpty)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 32),
            child: Center(child: Text(t('no_managers'))),
          ),
        if (fms.isNotEmpty) ...[
          Text(t('select_manager'),
              style: Theme.of(context).textTheme.labelLarge),
          const SizedBox(height: 8),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: Row(children: fms.map((fm) {
              final id = fm['id'] as String;
              return Padding(
                padding: const EdgeInsets.only(right: 8),
                child: ChoiceChip(
                  selected: currentManager == id,
                  avatar: Icon(_managerIcon(id), size: 18),
                  label: Text(
                    '${fm['name']}${fm['detected'] == true ? '' : ' · ${t('not_detected')}'}',
                  ),
                  onSelected: (_) => setState(
                      () => currentManager = id),
                ),
              );
            }).toList()),
          ),
          const SizedBox(height: 16),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            crossAxisAlignment:
                WrapCrossAlignment.center,
            children: [
              SizedBox(
                width: searchWidth,
                child: TextField(
                  decoration: InputDecoration(
                    hintText: t('search'),
                    prefixIcon: const Icon(Icons.search),
                    isDense: true,
                    border: const OutlineInputBorder(),
                  ),
                  onChanged: (value) =>
                      setState(() => search = value),
                ),
              ),
              for (final item in [
                'all', 'recommended', 'installed',
              ])
                ChoiceChip(
                  label: Text(t(item == 'all'
                      ? 'all'
                      : item == 'recommended'
                          ? 'only_recommended'
                          : 'only_installed')),
                  selected: filter == item,
                  onSelected: (_) =>
                      setState(() => filter = item),
                ),
            ],
          ),
          const SizedBox(height: 16),
        ],
        if (fms.isNotEmpty && filtered.isEmpty)
          Center(child: Text(t('no_results')))
        else if (fms.isNotEmpty && filtered.isNotEmpty)
          ...List.generate(filtered.length, (index) => _extensionCard(filtered[index]))
        else
          const SizedBox.shrink(),
        const SizedBox(height: 20),
        Text(
          '${t('version')}: $appVersion  ·  ${t('runtime_note')}',
          style: Theme.of(context).textTheme.bodySmall,
          textAlign: TextAlign.center,
        ),
      ],
    );
  }
}