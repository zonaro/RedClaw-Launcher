#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# NAME: Deb Installer — Nautilus Python Extension
# DESC: Visual installer for .deb packages launched from Nautilus
# AUTHOR: Tof
# VERSION: 1.0
# LICENSE: GNU General Public License v3.0
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
#
# INSTALL:
#   cp deb-installer.py ~/.local/share/nautilus-python/extensions/
#   nautilus -q

import os
import subprocess
import threading
import locale
import shlex

from deb_install import install_user, native_install_command
from deb_package import package_info

import gi
gi.require_version("Gtk",     "4.0")
gi.require_version("Adw",     "1")
try:
    gi.require_version("Nautilus","4.0")
except ValueError:
    pass  # Nautilus >= 4.1 pre-loaded by nautilus-python (e.g. Nautilus 50)
from gi.repository import GObject, Gtk, Adw, GLib, Pango, Nautilus

# ---------------------------------------------------------------------------
# i18n
# ---------------------------------------------------------------------------
try:
    from nautilus_i18n import resolve_locale
except ImportError:  # nautilus_i18n.py not installed next to this file
    def resolve_locale():
        return locale.getlocale()[0] or ""

_lang = resolve_locale()

if _lang.startswith("fr"):
    T = {
        "menu_label":    "Installer le paquet",
        "title":         "Installation de paquet",
        "package":       "Paquet :",
        "install":       "Installer",
        "close":         "Fermer",
        "cancel":        "Annuler",
        "installing":    "Installation en cours…",
        "success":       "✓ Installation terminée avec succès.",
        "error":         "✗ Erreur lors de l'installation.",
        "cancelled":     "Installation annulée.",
        "need_password": "Authentification requise (mot de passe sudo).",
        "not_deb":       "Ce fichier n'est pas un paquet .deb valide.",
        "confirm":       "Voulez-vous installer ce paquet ?",
        "warning":       "⚠ L'installation de paquets tiers peut être risquée.\nVérifiez la source avant de continuer.",
        "deps_none":     "Aucune dépendance supplémentaire requise.",
        "deps_title":    "Dépendances qui seront installées :",
        "deps_checking": "Vérification des dépendances…",
        "deps_error":    "Impossible de vérifier les dépendances.",
        "tip_install":   "Installer ce paquet .deb",
    }
elif _lang.startswith("de"):
    T = {
        "menu_label":    "Paket installieren",
        "title":         "Paketinstallation",
        "package":       "Paket:",
        "install":       "Installieren",
        "close":         "Schließen",
        "cancel":        "Abbrechen",
        "installing":    "Installation läuft…",
        "success":       "✓ Installation erfolgreich abgeschlossen.",
        "error":         "✗ Fehler bei der Installation.",
        "cancelled":     "Installation abgebrochen.",
        "need_password": "Authentifizierung erforderlich (sudo-Passwort).",
        "not_deb":       "Diese Datei ist kein gültiges .deb-Paket.",
        "confirm":       "Möchten Sie dieses Paket installieren?",
        "warning":       "⚠ Die Installation von Drittanbieter-Paketen kann riskant sein.\nBitte Quelle vor der Installation prüfen.",
        "deps_none":     "Keine zusätzlichen Abhängigkeiten erforderlich.",
        "deps_title":    "Folgende Abhängigkeiten werden installiert:",
        "deps_checking": "Abhängigkeiten werden geprüft…",
        "deps_error":    "Abhängigkeiten konnten nicht geprüft werden.",
        "tip_install":   "Dieses .deb-Paket installieren",
    }
elif _lang.startswith("es"):
    T = {
        "menu_label":    "Instalar paquete",
        "title":         "Instalación de paquete",
        "package":       "Paquete:",
        "install":       "Instalar",
        "close":         "Cerrar",
        "cancel":        "Cancelar",
        "installing":    "Instalando…",
        "success":       "✓ Instalación completada con éxito.",
        "error":         "✗ Error durante la instalación.",
        "cancelled":     "Instalación cancelada.",
        "need_password": "Autenticación requerida (contraseña sudo).",
        "not_deb":       "Este archivo no es un paquete .deb válido.",
        "confirm":       "¿Desea instalar este paquete?",
        "warning":       "⚠ Instalar paquetes de terceros puede ser riesgoso.\nVerifique la fuente antes de continuar.",
        "deps_none":     "No se requieren dependencias adicionales.",
        "deps_title":    "Dependencias que se instalarán:",
        "deps_checking": "Comprobando dependencias…",
        "deps_error":    "No se pudieron comprobar las dependencias.",
        "tip_install":   "Instalar este paquete .deb",
    }
elif _lang.startswith("pt"):
    T = {
        "menu_label":    "Instalar pacote",
        "title":         "Instalação de pacote",
        "package":       "Pacote:",
        "install":       "Instalar",
        "close":         "Fechar",
        "cancel":        "Cancelar",
        "installing":    "Instalando…",
        "success":       "✓ Instalação concluída com sucesso.",
        "error":         "✗ Erro durante a instalação.",
        "cancelled":     "Instalação cancelada.",
        "need_password": "Autenticação necessária (senha sudo).",
        "not_deb":       "Este arquivo não é um pacote .deb válido.",
        "confirm":       "Deseja instalar este pacote?",
        "warning":       "⚠ Instalar pacotes de terceiros pode ser arriscado.\nVerifique a fonte antes de continuar.",
        "deps_none":     "Nenhuma dependência adicional necessária.",
        "deps_title":    "Dependências que serão instaladas:",
        "deps_checking": "Verificando dependências…",
        "deps_error":    "Não foi possível verificar as dependências.",
        "tip_install":   "Instalar este pacote .deb",
    }
else:
    T = {
        "menu_label":    "Install package",
        "title":         "Package Installation",
        "package":       "Package:",
        "install":       "Install",
        "close":         "Close",
        "cancel":        "Cancel",
        "installing":    "Installing…",
        "success":       "✓ Installation completed successfully.",
        "error":         "✗ Installation failed.",
        "cancelled":     "Installation cancelled.",
        "need_password": "Authentication required (sudo password).",
        "not_deb":       "This file is not a valid .deb package.",
        "confirm":       "Do you want to install this package?",
        "warning":       "⚠ Installing third-party packages can be risky.\nPlease verify the source before continuing.",
        "deps_none":     "No additional dependencies required.",
        "deps_title":    "Dependencies that will be installed:",
        "deps_checking": "Checking dependencies…",
        "deps_error":    "Could not check dependencies.",
        "tip_install":   "Install this .deb package",
    }

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

T["portable_info"] = {
    "pt": "Sem APT: instalação isolada para este usuário, sem senha. Dependências, serviços e scripts Debian não serão instalados; a compatibilidade do aplicativo não é garantida.",
    "es": "Sin APT: instalación aislada para este usuario, sin contraseña. No se instalarán dependencias, servicios ni scripts de Debian; la compatibilidad de la aplicación no está garantizada.",
    "fr": "Sans APT : installation isolée pour cet utilisateur, sans mot de passe. Dépendances, services et scripts Debian non installés ; compatibilité de l'application non garantie.",
    "de": "Ohne APT: isolierte Installation für diesen Benutzer, ohne Passwort. Debian-Abhängigkeiten, Dienste und Skripte werden nicht installiert; Anwendungskompatibilität nicht garantiert.",
}.get(_lang[:2], "Without APT: isolated installation for this user, without a password. Debian dependencies, services and scripts are not installed; application compatibility is not guaranteed.")

def _nautilus_window():
    app = Gtk.Application.get_default()
    return app.get_active_window() if app else None

def _check_deps(path, apt):
    """Inspect native dependencies only when an APT capability is present."""
    try:
        pkg_name = _pkg_info(path)[0]
        out = subprocess.check_output(
            [apt, "install", "--simulate", "--no-install-recommends", os.path.abspath(path)],
            stderr=subprocess.STDOUT).decode(errors="replace")
        deps = []
        for line in out.splitlines():
            # Les lignes "Inst paquet" indiquent ce qui sera installé
            if line.startswith("Inst "):
                parts = line.split()
                pkg = parts[1]
                ver = parts[2] if len(parts) > 2 else ""
                # Exclure le paquet lui-même
                if pkg != pkg_name:
                    deps.append(f"{pkg} {ver}".strip())
        return deps
    except Exception:
        return None  # None = erreur


def _pkg_info(path):
    """Read package information on any distribution, without dpkg-deb."""
    try:
        info = package_info(path)
        name    = info.get("Package", os.path.basename(path))
        version = info.get("Version", "")
        desc    = info.get("Description", "")
        return name, version, desc
    except Exception:
        return os.path.basename(path), "", ""

# ---------------------------------------------------------------------------
# Installer Window
# ---------------------------------------------------------------------------

class DebInstallerWindow(Adw.Window):
    __gtype_name__ = "DebInstallerWindow"

    def __init__(self, deb_path):
        super().__init__(title=T["title"])
        self.set_default_size(620, 480)
        self.set_resizable(True)
        self.set_transient_for(_nautilus_window())
        self._deb_path   = deb_path
        self._process    = None
        self._cancelled  = False
        self._done       = False
        self._running    = False
        self._native_command = native_install_command(deb_path)

        tv  = Adw.ToolbarView()
        hdr = Adw.HeaderBar()
        hdr.set_decoration_layout(":close")
        hdr.set_title_widget(Gtk.Label(label=T["title"]))
        tv.add_top_bar(hdr)

        main = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        main.set_vexpand(True)

        # ── Infos paquet ──────────────────────────────────────────────────────
        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info_box.set_margin_start(16)
        info_box.set_margin_end(16)
        info_box.set_margin_top(12)
        info_box.set_margin_bottom(8)

        name, version, desc = _pkg_info(deb_path)
        pkg_filename = os.path.basename(deb_path)

        # Icône + nom fichier
        title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        pkg_icon  = Gtk.Image.new_from_icon_name("application-x-deb")
        pkg_icon.set_pixel_size(48)
        title_box.append(pkg_icon)

        name_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        name_lbl = Gtk.Label(label=name if name else pkg_filename)
        name_lbl.set_halign(Gtk.Align.START)
        name_lbl.add_css_class("title-2")
        name_box.append(name_lbl)

        if version:
            ver_lbl = Gtk.Label(label=f"v{version}")
            ver_lbl.set_halign(Gtk.Align.START)
            ver_lbl.add_css_class("dim-label")
            name_box.append(ver_lbl)

        file_lbl = Gtk.Label(label=pkg_filename)
        file_lbl.set_halign(Gtk.Align.START)
        file_lbl.add_css_class("dim-label")
        file_lbl.add_css_class("caption")
        file_lbl.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        name_box.append(file_lbl)

        title_box.append(name_box)
        info_box.append(title_box)

        if desc:
            desc_lbl = Gtk.Label(label=desc)
            desc_lbl.set_halign(Gtk.Align.START)
            desc_lbl.set_wrap(True)
            desc_lbl.set_xalign(0)
            desc_lbl.add_css_class("dim-label")
            desc_lbl.set_margin_top(4)
            info_box.append(desc_lbl)

        # Warning
        warn_lbl = Gtk.Label(label=T["warning"])
        warn_lbl.set_halign(Gtk.Align.START)
        warn_lbl.set_wrap(True)
        warn_lbl.set_xalign(0)
        warn_lbl.add_css_class("warning")
        warn_lbl.set_margin_top(6)
        info_box.append(warn_lbl)

        # Dépendances — dans un ScrolledWindow pour ne pas pousser les boutons
        deps_scroll = Gtk.ScrolledWindow()
        deps_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        deps_scroll.set_max_content_height(160)
        deps_scroll.set_propagate_natural_height(True)

        self._deps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._deps_box.set_margin_start(16)
        self._deps_box.set_margin_end(16)
        self._deps_box.set_margin_top(4)
        self._deps_box.set_margin_bottom(8)
        deps_scroll.set_child(self._deps_box)

        self._deps_spinner = Gtk.Spinner()
        self._deps_spinner.start()
        deps_loading_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        deps_loading_box.append(self._deps_spinner)
        deps_loading_lbl = Gtk.Label(label=T["deps_checking"])
        deps_loading_lbl.add_css_class("dim-label")
        deps_loading_box.append(deps_loading_lbl)
        self._deps_box.append(deps_loading_box)
        self._deps_loading_box = deps_loading_box

        info_box.append(deps_scroll)

        main.append(info_box)
        main.append(Gtk.Separator())

        # Lancer la vérification des dépendances en arrière-plan
        threading.Thread(target=self._load_deps, daemon=True).start()

        # ── Terminal output ───────────────────────────────────────────────────
        scroll = Gtk.ScrolledWindow()
        scroll.set_vexpand(True)
        scroll.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)

        self._textview = Gtk.TextView()
        self._textview.set_editable(False)
        self._textview.set_cursor_visible(False)
        self._textview.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._textview.set_margin_start(8)
        self._textview.set_margin_end(8)
        self._textview.set_margin_top(6)
        self._textview.set_margin_bottom(6)
        self._textview.add_css_class("monospace")
        self._buffer = self._textview.get_buffer()

        # Tags couleur
        self._tag_ok  = self._buffer.create_tag("ok",    foreground="#33d17a")
        self._tag_err = self._buffer.create_tag("error", foreground="#e01b24")
        self._tag_dim = self._buffer.create_tag("dim",   foreground="#9a9996")

        scroll.set_child(self._textview)
        main.append(scroll)
        main.append(Gtk.Separator())

        # ── Barre de statut + boutons ─────────────────────────────────────────
        bottom = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bottom.set_margin_start(12)
        bottom.set_margin_end(12)
        bottom.set_margin_top(8)
        bottom.set_margin_bottom(8)

        self._status_lbl = Gtk.Label(label=T["confirm"])
        self._status_lbl.set_halign(Gtk.Align.START)
        self._status_lbl.set_hexpand(True)
        self._status_lbl.set_wrap(True)
        bottom.append(self._status_lbl)

        self._btn_cancel = Gtk.Button(label=T["cancel"])
        self._btn_cancel.connect("clicked", self._on_cancel)
        bottom.append(self._btn_cancel)

        self._btn_install = Gtk.Button(label=T["install"])
        self._btn_install.add_css_class("suggested-action")
        self._btn_install.connect("clicked", self._on_install)
        bottom.append(self._btn_install)

        self._btn_close = Gtk.Button(label=T["close"])
        self._btn_close.set_visible(False)
        self._btn_close.connect("clicked", lambda _: self.close())
        bottom.append(self._btn_close)

        main.append(bottom)
        tv.set_content(main)
        self.set_content(tv)

    def present(self):
        # Wayland: presenting synchronously from a menu-activate handler leaves
        # pointer events stuck on the dying Nautilus menu, so the popup shows up
        # with dead buttons. One idle turn lets the menu dismiss first.
        GLib.idle_add(super().present)

    # ── Dépendances ───────────────────────────────────────────────────────────

    def _load_deps(self):
        deps = _check_deps(self._deb_path, self._native_command[1]) if self._native_command else None
        GLib.idle_add(self._show_deps, deps)

    def _show_deps(self, deps):
        # Supprimer le spinner
        self._deps_box.remove(self._deps_loading_box)

        if not self._native_command:
            lbl = Gtk.Label(label=T["portable_info"])
            lbl.set_halign(Gtk.Align.START)
            lbl.set_wrap(True)
            self._deps_box.append(lbl)
        elif deps is None:
            lbl = Gtk.Label(label=T["deps_error"])
            lbl.set_halign(Gtk.Align.START)
            lbl.add_css_class("dim-label")
            self._deps_box.append(lbl)
        elif not deps:
            lbl = Gtk.Label(label=T["deps_none"])
            lbl.set_halign(Gtk.Align.START)
            lbl.add_css_class("dim-label")
            lbl.add_css_class("success")
            self._deps_box.append(lbl)
        else:
            title = Gtk.Label(label=T["deps_title"])
            title.set_halign(Gtk.Align.START)
            title.add_css_class("heading")
            self._deps_box.append(title)
            for dep in deps:
                dep_lbl = Gtk.Label(label=f"  • {dep}")
                dep_lbl.set_halign(Gtk.Align.START)
                dep_lbl.add_css_class("dim-label")
                self._deps_box.append(dep_lbl)

    # ── Helpers TextView ──────────────────────────────────────────────────────

    def _append_text(self, text, tag=None):
        """Ajoute du texte dans le terminal et scrolle vers le bas."""
        end = self._buffer.get_end_iter()
        if tag:
            self._buffer.insert_with_tags(end, text, tag)
        else:
            self._buffer.insert(end, text)
        # Auto-scroll
        adj = self._textview.get_parent().get_vadjustment()
        adj.set_value(adj.get_upper())

    # ── Installation ──────────────────────────────────────────────────────────

    def _on_install(self, _):
        if self._done or self._running:
            return
        self._running = True
        self._btn_install.set_sensitive(False)
        self._btn_cancel.set_sensitive(True)
        self._status_lbl.set_text(T["installing"])
        text = ("$ " + shlex.join(self._native_command)
                if self._native_command else T["portable_info"])
        self._append_text(text + "\n", self._tag_dim)
        threading.Thread(target=self._run_install, daemon=True).start()

    def _run_install(self):
        try:
            if not self._native_command:
                install_user(self._deb_path,
                             log=lambda text: GLib.idle_add(self._append_text, text),
                             cancelled=lambda: self._cancelled)
                GLib.idle_add(self._on_done, True, False)
                return
            with subprocess.Popen(
                self._native_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            ) as process:
                self._process = process
                for line in process.stdout:
                    if self._cancelled:
                        break
                    GLib.idle_add(self._append_text, line)
                rc = process.wait()
            self._process = None

            if self._cancelled:
                GLib.idle_add(self._on_done, False, True)
            elif rc == 0:
                GLib.idle_add(self._on_done, True, False)
            else:
                GLib.idle_add(self._on_done, False, False)

        except InterruptedError:
            GLib.idle_add(self._on_done, False, True)
        except Exception as e:
            GLib.idle_add(self._append_text, f"\n{e}\n", self._tag_err)
            GLib.idle_add(self._on_done, False, False)

    def _on_done(self, success, cancelled):
        if self._done:
            return
        self._done = True
        self._running = False
        self._btn_cancel.set_visible(False)
        self._btn_install.set_visible(False)
        self._btn_close.set_visible(True)

        if cancelled:
            self._status_lbl.set_text(T["cancelled"])
            self._append_text(f"\n{T['cancelled']}\n", self._tag_dim)
        elif success:
            self._status_lbl.set_text(T["success"])
            self._append_text(f"\n{T['success']}\n", self._tag_ok)
        else:
            self._status_lbl.set_text(T["error"])
            self._append_text(f"\n{T['error']}\n", self._tag_err)

    def _on_cancel(self, _):
        self._cancelled = True
        if self._process and self._process.poll() is None:
            try:
                self._process.terminate()
            except Exception:
                pass
        if not self._done and not self._running:
            self._on_done(False, True)

# ---------------------------------------------------------------------------
# Extension Nautilus
# ---------------------------------------------------------------------------

class DebInstallerExtension(GObject.GObject, Nautilus.MenuProvider):
    __gtype_name__ = "DebInstallerExtension"

    def get_file_items(self, files):
        if len(files) != 1:
            return []
        f = files[0]
        if f.get_uri_scheme() != "file":
            return []
        path = f.get_location().get_path()
        if not path or not path.lower().endswith(".deb"):
            return []

        item = Nautilus.MenuItem(
            name  = "DebInstaller::Install",
            label = T["menu_label"],
            tip   = T["tip_install"],
            icon  = "system-software-install-symbolic",
        )
        item.connect("activate", lambda *_: DebInstallerWindow(path).present())
        return [item]

    def get_background_items(self, folder):
        return []
