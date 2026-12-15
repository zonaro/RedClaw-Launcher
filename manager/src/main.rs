//! RedClaw Launcher native GNOME interface.
//! The existing Python JSON CLI is the installation authority.  No scripts
//! from discovered repositories are executed by this client.
use adw::gtk;
use adw::prelude::*;
use adw::{glib, Application, ApplicationWindow};
use serde_json::Value;
use std::cell::{Cell, RefCell};
use std::path::PathBuf;
use std::process::Command;
use std::rc::Rc;
use std::sync::{mpsc, OnceLock};
use std::thread;
use std::time::Duration;

fn value<'a>(item: &'a Value, key: &str) -> &'a str {
    item.get(key).and_then(Value::as_str).unwrap_or("")
}

fn tr(language: &str, key: &str) -> String {
    static TRANSLATIONS: OnceLock<Value> = OnceLock::new();
    let data = TRANSLATIONS.get_or_init(|| {
        serde_json::from_str(include_str!("../i18n.json"))
            .expect("translations are generated from the original Flutter strings")
    });
    data.get(key)
        .and_then(|row| row.get(language).or_else(|| row.get("en")))
        .and_then(Value::as_str)
        .unwrap_or(key).to_owned()
}

fn backend_path() -> Result<PathBuf, String> {
    if let Ok(path) = std::env::var("REDCLAW_BACKEND") {
        let path = PathBuf::from(path);
        if path.is_file() { return Ok(path); }
        return Err("REDCLAW_BACKEND aponta para um arquivo inexistente".into());
    }
    for name in ["../backend/redclaw.py", "backend/redclaw.py",
                 "/usr/share/redclaw-file-tools/backend/redclaw.py"] {
        let path = PathBuf::from(name);
        if path.is_file() { return Ok(path); }
    }
    Err("Backend Python não encontrado. Configure REDCLAW_BACKEND.".into())
}

fn backend(args: &[String]) -> Result<Value, String> {
    let script = backend_path()?;
    let output = Command::new("python3").arg(script).arg("--json").args(args)
        // Never inject AppImage GTK/GLib libraries into host Python.
        .env_remove("LD_LIBRARY_PATH")
        .env_remove("GI_TYPELIB_PATH")
        .env_remove("PYTHONPATH")
        .output().map_err(|e| format!("Falha ao executar Python: {e}"))?;
    let text = String::from_utf8_lossy(&output.stdout);
    let reply: Value = serde_json::from_str(&text)
        .map_err(|_| format!("Resposta inválida do backend: {}",
                            String::from_utf8_lossy(&output.stderr)))?;
    if !output.status.success() || reply.get("ok") == Some(&Value::Bool(false)) {
        return Err(value(&reply, "error").to_string());
    }
    Ok(reply)
}

// All blocking work happens outside the GTK main loop.
fn background<T: Send + 'static>(
    work: impl FnOnce() -> T + Send + 'static,
    done: impl FnOnce(T) + 'static,
) {
    let (tx, rx) = mpsc::channel();
    thread::spawn(move || { let _ = tx.send(work()); });
    let mut done = Some(done);
    glib::timeout_add_local(Duration::from_millis(90), move || match rx.try_recv() {
        Ok(result) => {
            if let Some(callback) = done.take() { callback(result); }
            glib::ControlFlow::Break
        }
        Err(mpsc::TryRecvError::Empty) => glib::ControlFlow::Continue,
        Err(mpsc::TryRecvError::Disconnected) => glib::ControlFlow::Break,
    });
}

#[derive(Clone)]
struct Ui {
    window: ApplicationWindow,
    overlay: adw::ToastOverlay,
    status: gtk::Label,
    files: gtk::Box,
    gnome: gtk::Box,
    projects: gtk::Box,
    scrcpy: gtk::Box,
    inventory: Rc<RefCell<Option<Value>>>,
    selected_manager: Rc<RefCell<String>>,
    search: gtk::SearchEntry,
    filter: gtk::ComboBoxText,
    language: gtk::ComboBoxText,
    busy: Rc<Cell<bool>>,
}

impl Ui {
    fn t(&self, key: &str) -> String {
        let language = self.language.active_id().map(|name| name.to_string())
            .unwrap_or_else(|| "en".into());
        tr(&language,key)
    }
    fn apply_language(&self) {
        self.search.set_placeholder_text(Some(&self.t("search")));
        let active = self.filter.active_id().map(|value| value.to_string())
            .unwrap_or_else(|| "all".to_owned());
        self.filter.remove_all();
        for (key, label) in [("all","all"),("recommended","only_recommended"),("installed","only_installed")] {
            self.filter.append(Some(key), &self.t(label));
        }
        self.filter.set_active_id(Some(&active));
        self.render();
    }
    fn notify(&self, message: &str) {
        self.status.set_text(message);
        self.overlay.add_toast(adw::Toast::new(message));
    }
    fn refresh(&self) {
        self.status.set_text("Consultando instalações locais…");
        let ui = self.clone();
        background(|| backend(&["inventory".into()]), move |result| match result {
            Ok(data) => {
                if let Some(saved) = data["extension_language"].as_str() {
                    if ["pt","en","es","fr","de"].contains(&saved) &&
                        ui.language.active_id().as_deref() != Some(saved) {
                        ui.language.set_active_id(Some(saved));
                    }
                }
                *ui.inventory.borrow_mut() = Some(data);
                ui.render();
                ui.status.set_text("Catálogo local atualizado.");
            }
            Err(err) => ui.notify(&format!("Erro: {err}")),
        });
    }
    fn clear(container: &gtk::Box) {
        while let Some(child) = container.first_child() { container.remove(&child); }
    }
    fn heading(container: &gtk::Box, title: &str, description: &str) {
        let heading = gtk::Label::new(Some(title));
        heading.add_css_class("title-2");
        heading.set_xalign(0.0);
        container.append(&heading);
        let desc = gtk::Label::new(Some(description));
        desc.set_xalign(0.0);
        desc.set_wrap(true);
        container.append(&desc);
    }
    fn render(&self) {
        self.render_files();
        self.render_gnome();
    }
    fn render_files(&self) {
        Self::clear(&self.files);
        Self::heading(&self.files, &self.t("subtitle"),
            "Gerencie separadamente cada extensão do catálogo para Nautilus e outros gerenciadores.");
        let inventory = self.inventory.borrow();
        let Some(data) = inventory.as_ref() else { return; };
        let managers = data["file_managers"].as_array();
        let controls = gtk::Box::new(gtk::Orientation::Horizontal, 6);
        if let Some(managers) = managers {
            if self.selected_manager.borrow().is_empty() {
                let desktop = std::env::var("XDG_CURRENT_DESKTOP").unwrap_or_default().to_lowercase();
                let defaults = [("plasma", "dolphin"), ("kde", "dolphin"), ("gnome", "nautilus"),
                    ("cinnamon", "nemo"), ("mate", "caja"), ("xfce", "thunar"),
                    ("lxqt", "pcmanfm-qt")];
                let wanted = defaults.iter().find(|(desktop_name, _)| desktop.contains(desktop_name))
                    .map(|(_, name)| *name);
                let preferred = managers.iter().find(|m| m["detected"] == true && Some(value(m,"id")) == wanted)
                    .or_else(|| managers.iter().find(|m| m["detected"] == true))
                    .or_else(|| managers.first());
                if let Some(first) = preferred { *self.selected_manager.borrow_mut() = value(first, "id").into(); }
            }
            for manager in managers {
                let id = value(manager, "id").to_owned();
                let detected = manager["detected"] == true;
                let title = if detected { value(manager,"name").to_owned() }
                    else { format!("{} · {}", value(manager,"name"), self.t("not_detected")) };
                let button = gtk::Button::with_label(&title);
                if id == *self.selected_manager.borrow() { button.add_css_class("suggested-action"); }
                let ui = self.clone();
                button.connect_clicked(move |_| {
                    *ui.selected_manager.borrow_mut() = id.clone();
                    ui.render_files();
                });
                controls.append(&button);
            }
        }
        self.files.append(&controls);
        if self.selected_manager.borrow().as_str() == "nautilus" {
            let import = gtk::Button::with_label("Importar extensão .py local…");
            import.set_halign(gtk::Align::Start);
            let ui = self.clone();
            import.connect_clicked(move |_| ui.pick_custom_file());
            self.files.append(&import);
        }
        if data["legacy_manager_present"] == true {
            let legacy = gtk::Box::new(gtk::Orientation::Horizontal, 8);
            let notice = gtk::Label::new(Some("Gerenciador antigo detectado no Nautilus."));
            notice.set_wrap(true);
            legacy.append(&notice);
            let button = gtk::Button::with_label("Aposentar gerenciador antigo…");
            let ui = self.clone();
            button.connect_clicked(move |_| ui.retire_legacy_manager());
            legacy.append(&button);
            self.files.append(&legacy);
        }
        let fm = self.selected_manager.borrow().clone();
        let detected = managers.and_then(|list| list.iter().find(|m| value(m,"id") == fm))
            .is_some_and(|m| m["detected"] == true);
        if !detected {
            let notice = gtk::Label::new(Some(
                "Gerenciador não instalado. Instale-o no sistema para habilitar as operações."));
            notice.set_wrap(true);
            self.files.append(&notice);
        }
        let list = gtk::ListBox::new();
        list.set_selection_mode(gtk::SelectionMode::None);
        list.add_css_class("boxed-list");
        let search = self.search.text().to_string().to_lowercase();
        let filter = self.filter.active_id().map(|s| s.to_string()).unwrap_or_else(|| "all".into());
        let mut entries: Vec<&Value> = data["extensions"].as_array()
            .map(|list| list.iter().collect()).unwrap_or_default();
        fn rank(recommendation: &str) -> i32 {
            match recommendation { "recommended" => 0, "optional" => 1, "conditional" => 2,
                "redundant" => 3, "incompatible" => 4, _ => 9 }
        }
        entries.sort_by(|a,b| {
            rank(value(&a["compatibility"][fm.as_str()],"recommendation"))
                .cmp(&rank(value(&b["compatibility"][fm.as_str()],"recommendation")))
                .then_with(|| value(a,"name").cmp(value(b,"name")))
        });
        let mut count = 0;
        for item in entries {
            let title = value(item,"name");
            let slug = value(item,"id");
            if !format!("{title} {slug}").to_lowercase().contains(&search) { continue; }
            let compatibility = &item["compatibility"][fm.as_str()];
            let status = value(compatibility,"status");
            let support = value(compatibility,"support");
            let recommendation = value(compatibility,"recommendation");
            if filter == "installed" && !matches!(status, "installed" | "disabled") { continue; }
            if filter == "recommended" && recommendation != "recommended" { continue; }
            let detail = format!("{} · {} · {} · {}\n{}",
                value(item,"category"), self.t(support), self.t(recommendation), self.t(status),
                value(compatibility,"reason"));
            let row = adw::ActionRow::builder().title(title).subtitle(detail.as_str()).build();
            let slug = slug.to_owned();
            let can_manage = detected && support != "unsupported"
                && !matches!(status, "external" | "external_disabled" | "modified");
            if can_manage {
                if matches!(status, "not_installed" | "installed") {
                    self.action_button(&row, &self.t(if status == "installed" { "update" } else { "install" }),
                        Target::File(fm.clone()), slug.clone(), Operation::Install);
                }
                if matches!(status, "installed" | "disabled") {
                    self.action_button(&row, &self.t(if status == "disabled" { "enable" } else { "disable" }),
                        Target::File(fm.clone()), slug.clone(),
                        if status == "disabled" { Operation::Enable } else { Operation::Disable });
                    self.action_button(&row, &self.t("remove"), Target::File(fm.clone()), slug.clone(), Operation::Remove);
                }
            }
            if detected && matches!(status,"external" | "external_disabled") && fm == "nautilus" {
                self.action_button(&row, &self.t("legacy_import"), Target::File(fm.clone()), slug, Operation::Adopt);
            }
            list.append(&row);
            count += 1;
        }
        if count == 0 {
            self.files.append(&gtk::Label::new(Some(&self.t("no_results"))));
        } else { self.files.append(&list); }
        if fm == "nautilus" {
            let custom = &data["custom_nautilus"]["items"];
            if let Some(items) = custom.as_array() {
                if !items.is_empty() {
                    Self::heading(&self.files, "Extensões Python locais",
                        "Arquivos .py importados manualmente, sem executar scripts de instalação.");
                    let local_list = gtk::ListBox::new();
                    local_list.add_css_class("boxed-list");
                    local_list.set_selection_mode(gtk::SelectionMode::None);
                    for item in items {
                        let name = value(item,"name");
                        let status = value(item,"status");
                        let row = adw::ActionRow::builder().title(name)
                            .subtitle(status_label(status)).build();
                        if status == "installed" {
                            let button = gtk::Button::with_label("Remover");
                            let ui = self.clone();
                            let entry = name.to_owned();
                            button.connect_clicked(move |_| ui.confirm_custom_remove(entry.clone()));
                            row.add_suffix(&button);
                        }
                        local_list.append(&row);
                    }
                    self.files.append(&local_list);
                }
            }
        }
    }
    fn render_gnome(&self) {
        Self::clear(&self.gnome);
        Self::heading(&self.gnome, "Projetos GNOME", "Extensões do GNOME Shell e provedores de pesquisa.");
        let inventory = self.inventory.borrow();
        let Some(data) = inventory.as_ref() else { return; };
        let section = &data["gnome"];
        let detected = section["detected"].as_bool().unwrap_or(false);
        let banner = gtk::Label::new(Some(if detected {
            "GNOME detectado. Selecione os projetos que deseja gerenciar."
        } else { "GNOME não detectado. A instalação está desativada nesta sessão." }));
        banner.set_xalign(0.0);
        banner.set_wrap(true);
        self.gnome.append(&banner);
        let list = gtk::ListBox::new();
        list.set_selection_mode(gtk::SelectionMode::None);
        list.add_css_class("boxed-list");
        for addon in section["addons"].as_array().into_iter().flatten() {
            let slug = value(addon, "id").to_string();
            let status = value(addon, "status");
            let subtitle = format!("{} · {} · {}\n{}",
                value(addon, "kind"), value(addon, "repo"),
                self.t(status), value(addon, "description"));
            let row = adw::ActionRow::builder()
                .title(value(addon, "name")).subtitle(subtitle.as_str()).build();
            let protected = matches!(status, "external" | "modified");
            if detected && !protected {
                if status == "not_installed" {
                    self.action_button(&row, &self.t("install"),
                        Target::Gnome, slug.clone(), Operation::Install);
                }
                if matches!(status, "installed" | "disabled") && value(addon,"kind") == "shell-extension" {
                    self.action_button(&row, &self.t(if status == "disabled" { "enable" } else { "disable" }),
                        Target::Gnome, slug.clone(),
                        if status == "disabled" { Operation::Enable } else { Operation::Disable });
                }
                if matches!(status, "installed" | "disabled") {
                    if matches!(slug.as_str(), "markdown-sticky-notes" | "web-search-provider") {
                        let configure = gtk::Button::with_label("Configurar");
                        let ui = self.clone();
                        let selected = slug.clone();
                        configure.connect_clicked(move |_| ui.configure_gnome(&selected));
                        row.add_suffix(&configure);
                    }
                    self.action_button(&row, &self.t("remove"), Target::Gnome, slug, Operation::Remove);
                }
            }
            list.append(&row);
        }
        self.gnome.append(&list);
    }
    fn configure_gnome(&self, name: &str) {
        let kind = name.to_string();
        let ui = self.clone();
        background(move || -> Result<(), String> {
            let mut command = match kind.as_str() {
                "markdown-sticky-notes" => {
                    let mut cmd = Command::new("gnome-extensions");
                    cmd.args(["prefs", "notes@redclaw.com.br"]);
                    cmd
                }
                "web-search-provider" => {
                    let home = std::env::var_os("HOME")
                        .ok_or_else(|| "HOME não encontrado".to_string())?;
                    Command::new(PathBuf::from(home).join(
                        ".local/bin/gnome-web-search-provider-config"))
                }
                _ => return Err("Configuração indisponível para este projeto.".into()),
            };
            command.env_remove("LD_LIBRARY_PATH")
                .env_remove("PYTHONPATH")
                .env_remove("GI_TYPELIB_PATH")
                .stdout(std::process::Stdio::null())
                .stderr(std::process::Stdio::null())
                .spawn()
                .map_err(|e| format!("Não foi possível abrir as preferências: {e}"))?;
            Ok(())
        }, move |result| {
            match result {
                Ok(_) => ui.status.set_text("Preferências abertas em uma janela separada."),
                Err(err) => ui.notify(&err),
            }
        });
    }
    fn pick_custom_file(&self) {
        if self.busy.get() { return; }
        let chooser = gtk::FileChooserNative::new(
            Some("Selecionar extensão Nautilus (.py)"), Some(&self.window),
            gtk::FileChooserAction::Open, Some("Selecionar"), Some("Cancelar"));
        let filter = gtk::FileFilter::new();
        filter.set_name(Some("Python (*.py)"));
        filter.add_pattern("*.py");
        chooser.set_filter(&filter);
        let ui = self.clone();
        chooser.connect_response(move |chooser, response| {
            if response == gtk::ResponseType::Accept {
                if let Some(path) = chooser.file().and_then(|file| file.path()) {
                    ui.prepare_custom(path.to_string_lossy().into_owned());
                }
            }
        });
        chooser.show();
    }
    fn prepare_custom(&self, source: String) {
        if self.busy.replace(true) { return; }
        let ui = self.clone();
        background(move || backend(&["custom-nautilus-plan".into(),"--source".into(),source]),
            move |result| match result {
                Ok(plan) => ui.confirm_custom_install(plan),
                Err(err) => {
                    ui.busy.set(false);
                    ui.notify(&format!("Não é possível importar essa extensão: {err}"));
                },
            });
    }
    fn confirm_custom_install(&self, plan: Value) {
        let dialog = gtk::Dialog::with_buttons(
            Some("Importar extensão Python do Nautilus?"), Some(&self.window),
            gtk::DialogFlags::MODAL,
            &[("Cancelar",gtk::ResponseType::Cancel),("Importar",gtk::ResponseType::Accept)]);
        dialog.set_default_size(550,-1);
        let content = dialog.content_area();
        content.set_margin_top(16);
        content.set_margin_bottom(16);
        content.set_margin_start(16);
        content.set_margin_end(16);
        content.set_spacing(12);
        let detail = format!(
            "Arquivo: {}\nDestino: {}\nSHA-256: {}\n\nATENÇÃO: Nautilus executará o código Python com as permissões do usuário. Inspecione o código antes de autorizar. Dependências adicionais não são instaladas automaticamente.",
            value(&plan,"source"), value(&plan,"destination"), value(&plan,"sha256"));
        let summary = gtk::Label::new(Some(&detail));
        summary.set_selectable(true);
        summary.set_wrap(true);
        summary.set_xalign(0.0);
        content.append(&summary);
        let approval = gtk::CheckButton::with_label(
            "Li o aviso e autorizo a importação do código Python selecionado.");
        content.append(&approval);
        let ui = self.clone();
        dialog.connect_response(move |dialog,response| {
            if response == gtk::ResponseType::Accept {
                if !approval.is_active() {
                    ui.busy.set(false);
                    ui.notify("Confirme que autoriza a execução da extensão pelo Nautilus.");
                    dialog.close();
                    return;
                }
                let args = vec!["custom-nautilus-install".into(),
                    "--source".into(),value(&plan,"source").into(),
                    "--sha256".into(),value(&plan,"sha256").into(),
                    "--yes".into(),"--approve-code".into()];
                let after = ui.clone();
                background(move || backend(&args), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Extensão importada. Reinicie o Nautilus."); after.refresh(); },
                        Err(err) => after.notify(&format!("Falha na importação: {err}")),
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn confirm_custom_remove(&self, name: String) {
        if self.busy.replace(true) { return; }
        let dialog = gtk::Dialog::with_buttons(Some("Remover extensão importada?"),
            Some(&self.window), gtk::DialogFlags::MODAL,
            &[("Cancelar", gtk::ResponseType::Cancel), ("Remover",gtk::ResponseType::Accept)]);
        let notice = gtk::Label::new(Some(&format!(
            "Remover apenas {} importada pelo RedClaw? Arquivos alterados não serão apagados.", name)));
        notice.set_margin_start(16);
        notice.set_margin_end(16);
        notice.set_margin_top(16);
        notice.set_margin_bottom(16);
        notice.set_wrap(true);
        dialog.content_area().append(&notice);
        let ui = self.clone();
        dialog.connect_response(move |dialog,response| {
            if response == gtk::ResponseType::Accept {
                let args = vec!["custom-nautilus-uninstall".into(),
                    "--name".into(), name.clone(), "--yes".into()];
                let after = ui.clone();
                background(move || backend(&args), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Extensão removida. Reinicie o Nautilus."); after.refresh(); }
                        Err(err) => after.notify(&format!("Falha na remoção: {err}")),
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn retire_legacy_manager(&self) {
        if self.busy.replace(true) { return; }
        let dialog = gtk::Dialog::with_buttons(
            Some("Aposentar gerenciador antigo"), Some(&self.window),
            gtk::DialogFlags::MODAL, &[
                ("Cancelar", gtk::ResponseType::Cancel),
                ("Remover do menu", gtk::ResponseType::Accept),
            ]);
        let notice = gtk::Label::new(Some(
            "O gerenciador antigo será separado do menu do Nautilus. Um backup é preservado; as demais extensões ficam intactas."));
        notice.set_wrap(true);
        notice.set_margin_top(18);
        notice.set_margin_bottom(18);
        notice.set_margin_start(18);
        notice.set_margin_end(18);
        dialog.content_area().append(&notice);
        let ui = self.clone();
        dialog.connect_response(move |dialog,response| {
            if response == gtk::ResponseType::Accept {
                let after = ui.clone();
                background(|| backend(&["retire-legacy-manager".into(),"--yes".into()]), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Gerenciador antigo desativado com backup."); after.refresh(); }
                        Err(err) => after.notify(&format!("Erro: {err}")),
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn action_button(&self, row: &adw::ActionRow, title: &str,
                     target: Target, slug: String, operation: Operation) {
        let button = gtk::Button::with_label(title);
        let ui = self.clone();
        button.connect_clicked(move |_| ui.prepare(target.clone(), slug.clone(), operation));
        row.add_suffix(&button);
    }
    fn prepare(&self, target: Target, slug: String, operation: Operation) {
        if self.busy.replace(true) { return; }
        // Compute a read-only plan before any installation; every mutation is
        // confirmed via a native modal dialog.
        if operation == Operation::Install || (matches!(target, Target::Gnome) && operation == Operation::Remove) {
            let mut args = match &target {
                Target::File(fm) => vec!["plan".to_owned(), "--fm".into(), fm.clone()],
                Target::Gnome => vec!["gnome-plan".to_owned()],
            };
            args.extend(["--slug".into(), slug.clone()]);
            let ui = self.clone();
            self.status.set_text("Verificando requisitos…");
            background(move || backend(&args), move |result| match result {
                Ok(plan) => ui.confirm(target, slug, operation, Some(plan)),
                Err(err) => { ui.busy.set(false); ui.notify(&format!("Não foi possível planejar: {err}")); },
            });
        } else {
            self.confirm(target, slug, operation, None);
        }
    }
    fn confirm(&self, target: Target, slug: String, operation: Operation, plan: Option<Value>) {
        let title = match operation {
            Operation::Install => "Confirmar instalação",
            Operation::Remove => "Confirmar remoção",
            Operation::Enable => "Ativar extensão",
            Operation::Disable => "Desativar extensão",
            Operation::Adopt => "Importar instalação existente",
        };
        let dialog = gtk::Dialog::with_buttons(Some(title), Some(&self.window),
            gtk::DialogFlags::MODAL, &[
                ("Cancelar", gtk::ResponseType::Cancel),
                ("Confirmar", gtk::ResponseType::Accept),
            ]);
        dialog.set_default_size(470, -1);
        let content = dialog.content_area();
        content.set_spacing(12);
        content.set_margin_top(12);
        content.set_margin_bottom(12);
        content.set_margin_start(18);
        content.set_margin_end(18);
        let summary = gtk::Label::new(Some(&format!(
            "{} · {}\nA operação será aplicada somente ao item selecionado.",
            slug, target.label()
        )));
        summary.set_wrap(true);
        summary.set_xalign(0.0);
        content.append(&summary);
        let mut blocked = false;
        let download_check = gtk::CheckButton::with_label(
            "Autorizo o download de arquivos externos do repositório indicado.");
        let deps_check = gtk::CheckButton::with_label(
            "Autorizo instalar dependências ausentes (pode solicitar privilégios).");
        let admin_check = gtk::CheckButton::with_label(
            "Autorizo as etapas administrativas indicadas no plano.");
        if let Some(plan) = &plan {
            if let Some(deps) = plan.get("dependencies") {
                let missing = deps["missing"].as_array().cloned().unwrap_or_default();
                let unresolved = deps["unresolved"].as_array().cloned().unwrap_or_default();
                let conflicts = plan["conflicts"].as_array().cloned().unwrap_or_default();
                let external = deps["external_tools"].as_array().cloned().unwrap_or_default();
                blocked = !unresolved.is_empty() || !conflicts.is_empty();
                if !missing.is_empty() {
                    let notice = gtk::Label::new(Some(&format!("Dependências ausentes: {missing:?}")));
                    notice.set_wrap(true);
                    content.append(&notice);
                    content.append(&deps_check);
                }
                if !external.is_empty() {
                    let notice = gtk::Label::new(Some(&format!(
                        "Ferramentas externas: {external:?}. Podem baixar aplicativos e modelos adicionais.")));
                    notice.set_wrap(true);
                    content.append(&notice);
                    content.append(&download_check);
                }
                if blocked {
                    content.append(&gtk::Label::new(Some(
                        "Há conflitos ou dependências não resolvidas; instalação bloqueada.")));
                }
            }
            if matches!(target, Target::Gnome) {
                let repo = value(&plan["addon"], "repo");
                let reference = value(&plan["addon"], "ref");
                let notice = gtk::Label::new(Some(&format!(
                    "Origem: {repo} ({reference}). Revise e autorize o download."
                )));
                notice.set_wrap(true);
                content.append(&notice);
                if operation == Operation::Install { content.append(&download_check); }
                if plan["privileged_required"].as_bool().unwrap_or(false) {
                    content.append(&admin_check);
                }
            }
        }
        if blocked {
            if let Some(button) = dialog.widget_for_response(gtk::ResponseType::Accept) {
                button.set_sensitive(false);
            }
        }
        let ui = self.clone();
        dialog.connect_response(move |dialog, response| {
            if response == gtk::ResponseType::Accept {
                if operation == Operation::Install && matches!(target, Target::Gnome)
                    && !download_check.is_active() {
                    ui.notify("É necessário autorizar o download antes de instalar.");
                    ui.busy.set(false);
                    dialog.close();
                    return;
                }
                if matches!(target, Target::Gnome)
                    && plan.as_ref().map(|p| p["privileged_required"] == true).unwrap_or(false)
                    && !admin_check.is_active() {
                    ui.notify("É necessário autorizar as etapas administrativas.");
                    ui.busy.set(false);
                    dialog.close();
                    return;
                }
                let missing_deps = plan.as_ref().is_some_and(|p| p["dependencies"]["missing"]
                    .as_array().is_some_and(|deps| !deps.is_empty()));
                let external = plan.as_ref().is_some_and(|p| p["dependencies"]["external_tools"]
                    .as_array().is_some_and(|deps| !deps.is_empty()));
                if operation == Operation::Install && missing_deps && !deps_check.is_active() {
                    ui.notify("Autorize as dependências para continuar.");
                    ui.busy.set(false);
                    dialog.close();
                    return;
                }
                if operation == Operation::Install && external && !download_check.is_active() {
                    ui.notify("Autorize o download das ferramentas externas para continuar.");
                    ui.busy.set(false);
                    dialog.close();
                    return;
                }
                let args = target.args(&slug, operation, deps_check.is_active(),
                                       download_check.is_active(), admin_check.is_active());
                ui.status.set_text("Executando operação…");
                let after = ui.clone();
                background(move || backend(&args), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Operação concluída."); after.refresh(); }
                        Err(err) => after.notify(&format!("Erro: {err}")),
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn refresh_scrcpy(&self) {
        Self::clear(&self.scrcpy);
        Self::heading(&self.scrcpy, "scrcpy / Android",
            "Instalação Linux do scrcpy usando o instalador oficial do projeto scrcpy-installer do Zonaro.");
        let ui = self.clone();
        background(|| backend(&["scrcpy-status".into()]), move |result| match result {
            Ok(data) => {
                let version = value(&data, "version");
                let installed = data["installed"] == true;
                let external = value(&data, "external");
                let summary = if installed {
                    format!("Instalado em ~/.local · Versão {version}")
                } else if !external.is_empty() {
                    format!("RedClaw não gerencia esta instalação. scrcpy encontrado em {external}")
                } else {
                    "Não instalado pelo RedClaw".to_string()
                };
                let label = gtk::Label::new(Some(&summary));
                label.set_xalign(0.0);
                label.set_wrap(true);
                ui.scrcpy.append(&label);
                let conflict = value(&data, "conflict");
                if !conflict.is_empty() {
                    let warning = gtk::Label::new(Some(&format!("Operação bloqueada: {conflict}")));
                    warning.set_xalign(0.0);
                    warning.set_wrap(true);
                    ui.scrcpy.append(&warning);
                }
                if data["supported"] != true {
                    let unsupported = gtk::Label::new(Some(
                        "Este adaptador suporta Linux x86_64 com glibc. Nas outras arquiteturas, use o gerenciador da distribuição."));
                    unsupported.set_wrap(true);
                    unsupported.set_xalign(0.0);
                    ui.scrcpy.append(&unsupported);
                }
                let buttons = gtk::Box::new(gtk::Orientation::Horizontal, 8);
                let install = gtk::Button::with_label(if installed { "Buscar atualização…" } else { "Instalar scrcpy…" });
                install.add_css_class("suggested-action");
                install.set_sensitive(data["supported"] == true && conflict.is_empty());
                let current = ui.clone();
                install.connect_clicked(move |_| current.prepare_scrcpy(false));
                buttons.append(&install);
                if installed {
                    let remove = gtk::Button::with_label("Desinstalar…");
                    remove.add_css_class("destructive-action");
                    remove.set_sensitive(conflict.is_empty());
                    let current = ui.clone();
                    remove.connect_clicked(move |_| current.prepare_scrcpy(true));
                    buttons.append(&remove);
                }
                let website = gtk::Button::with_label("Repositório do instalador");
                website.connect_clicked(|_| {
                    let _ = gtk::gio::AppInfo::launch_default_for_uri(
                        "https://github.com/zonaro/scrcpy-installer",
                        None::<&gtk::gio::AppLaunchContext>);
                });
                buttons.append(&website);
                ui.scrcpy.append(&buttons);
                let note = gtk::Label::new(Some(
                    "O instalador é uma cópia revisada do scrcpy-installer e usa releases oficiais Genymobile/scrcpy com SHA-256 obrigatório. Operação limitada a ~/.local, sem sudo e sem instalar dependências. Para ativar depuração USB e criar atalhos por dispositivo, consulte o repositório."));
                note.set_wrap(true);
                note.set_xalign(0.0);
                ui.scrcpy.append(&note);
            }
            Err(err) => ui.notify(&format!("scrcpy: {err}")),
        });
    }
    fn prepare_scrcpy(&self, remove: bool) {
        if self.busy.replace(true) { return; }
        if remove {
            self.confirm_scrcpy(None);
        } else {
            self.status.set_text("Consultando a release oficial do scrcpy…");
            let ui = self.clone();
            background(|| backend(&["scrcpy-plan".into()]), move |result| match result {
                Ok(plan) => ui.confirm_scrcpy(Some(plan)),
                Err(err) => {
                    ui.busy.set(false);
                    ui.notify(&format!("scrcpy: {err}"));
                }
            });
        }
    }
    fn confirm_scrcpy(&self, plan: Option<Value>) {
        let remove = plan.is_none();
        let dialog = gtk::Dialog::with_buttons(
            Some(if remove { "Desinstalar scrcpy?" } else { "Instalar scrcpy?" }),
            Some(&self.window), gtk::DialogFlags::MODAL,
            &[("Cancelar", gtk::ResponseType::Cancel),
              (if remove { "Remover" } else { "Instalar" }, gtk::ResponseType::Accept)]);
        dialog.set_default_size(530, -1);
        let area = dialog.content_area();
        area.set_margin_top(16);
        area.set_margin_bottom(16);
        area.set_margin_start(16);
        area.set_margin_end(16);
        area.set_spacing(12);
        let message = if let Some(plan) = &plan {
            format!("Release oficial: {}\nDestino: {}\nFonte: {}\n\nNenhum pacote do sistema será instalado. O checksum SHA-256 é obrigatório e a operação não usa sudo. Confirme apenas se confia na origem.",
                value(plan,"tag"),value(plan,"local_prefix"),value(plan,"download_origin"))
        } else {
            "Remover apenas a instalação local do scrcpy (~/.local) gerenciada pelo instalador. Versões instaladas pelo sistema não serão removidas.".to_string()
        };
        let label = gtk::Label::new(Some(&message));
        label.set_xalign(0.0);
        label.set_wrap(true);
        label.set_selectable(true);
        area.append(&label);
        let approval = gtk::CheckButton::with_label("Autorizo baixar e instalar o executável da release oficial.");
        if !remove { area.append(&approval); }
        let ui = self.clone();
        dialog.connect_response(move |dialog,response| {
            if response == gtk::ResponseType::Accept {
                if !remove && !approval.is_active() {
                    ui.busy.set(false);
                    ui.notify("Autorize o download para instalar.");
                    dialog.close();
                    return;
                }
                let args = if let Some(plan) = &plan {
                    vec!["scrcpy-install".into(),"--tag".into(),value(plan,"tag").into(),
                         "--yes".into(),"--approve-download".into()]
                } else {
                    vec!["scrcpy-uninstall".into(),"--yes".into()]
                };
                ui.status.set_text(if remove { "Removendo scrcpy…" } else { "Instalando scrcpy…" });
                let after = ui.clone();
                background(move || backend(&args), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Operação scrcpy concluída."); after.refresh_scrcpy(); }
                        Err(err) => { after.notify(&format!("scrcpy: {err}")); after.refresh_scrcpy(); }
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn refresh_appimage_grab(&self) {
        let ui = self.clone();
        background(|| backend(&["appimage-grab-status".into()]), move |result| match result {
            Ok(data) => {
                let installed = data["installed"] == true;
                let conflict = value(&data, "conflict");
                let revision = value(&data, "revision");
                let subtitle = if !conflict.is_empty() {
                    format!("Instalação não gerenciada ou modificada · {conflict}")
                } else if installed {
                    format!("Bridge e navegador · Instalado na revisão {}", &revision[..revision.len().min(12)])
                } else {
                    "Extensão de navegador e bridge Python · Instalação manual no navegador após baixar".into()
                };
                let list = gtk::ListBox::new();
                list.set_selection_mode(gtk::SelectionMode::None);
                list.add_css_class("boxed-list");
                let row = adw::ActionRow::builder().title("AppImage Grab")
                    .subtitle(subtitle.as_str()).build();
                if data["supported"] == true && conflict.is_empty() {
                    let install = gtk::Button::with_label(if installed { "Atualizar…" } else { "Instalar…" });
                    let current = ui.clone();
                    install.connect_clicked(move |_| current.prepare_appimage_grab(false));
                    row.add_suffix(&install);
                    if installed {
                        let remove = gtk::Button::with_label("Remover…");
                        let current = ui.clone();
                        remove.connect_clicked(move |_| current.prepare_appimage_grab(true));
                        row.add_suffix(&remove);
                    }
                }
                let guide = value(&data, "guide");
                if !guide.is_empty() {
                    let button = gtk::Button::with_label("Abrir guia");
                    let guide_path = guide.to_string();
                    button.connect_clicked(move |_| {
                        let file = gtk::gio::File::for_path(&guide_path);
                        let _ = gtk::gio::AppInfo::launch_default_for_uri(
                            &file.uri(), None::<&gtk::gio::AppLaunchContext>);
                    });
                    row.add_suffix(&button);
                }
                let repository = gtk::Button::with_label("GitHub");
                repository.connect_clicked(|_| {
                    let _ = gtk::gio::AppInfo::launch_default_for_uri(
                        "https://github.com/zonaro/AppImage-Grab",
                        None::<&gtk::gio::AppLaunchContext>);
                });
                row.add_suffix(&repository);
                list.append(&row);
                ui.projects.append(&list);
                let explain = gtk::Label::new(Some(
                    "O RedClaw instala o Native Messaging Host e prepara arquivos para Chrome/Chromium e Firefox. A ativação da extensão continua manual no navegador; Gear Lever ou Shelly gerenciam os AppImages baixados."));
                explain.set_xalign(0.0);
                explain.set_wrap(true);
                ui.projects.append(&explain);
            }
            Err(err) => ui.notify(&format!("AppImage Grab: {err}")),
        });
    }
    fn prepare_appimage_grab(&self, remove: bool) {
        if self.busy.replace(true) { return; }
        if remove {
            self.confirm_appimage_grab(None);
        } else {
            self.status.set_text("Verificando a revisão do AppImage Grab no GitHub…");
            let ui = self.clone();
            background(|| backend(&["appimage-grab-plan".into()]), move |result| {
                match result {
                    Ok(plan) => ui.confirm_appimage_grab(Some(plan)),
                    Err(err) => {
                        ui.busy.set(false);
                        ui.notify(&format!("AppImage Grab: {err}"));
                    }
                }
            });
        }
    }
    fn confirm_appimage_grab(&self, plan: Option<Value>) {
        let remove = plan.is_none();
        let dialog = gtk::Dialog::with_buttons(
            Some(if remove { "Remover AppImage Grab?" } else { "Instalar AppImage Grab?" }),
            Some(&self.window), gtk::DialogFlags::MODAL,
            &[("Cancelar", gtk::ResponseType::Cancel),
              (if remove { "Remover" } else { "Instalar" }, gtk::ResponseType::Accept)]);
        dialog.set_default_size(560,-1);
        let area = dialog.content_area();
        area.set_spacing(12);
        area.set_margin_top(16);
        area.set_margin_bottom(16);
        area.set_margin_start(16);
        area.set_margin_end(16);
        let details = if let Some(plan) = &plan {
            let rev = value(plan,"latest_revision");
            format!(
                "Origem: zonaro/AppImage-Grab\nRevisão Git: {rev}\nDestino: {}\n\nO RedClaw baixa e executa o instalador desta revisão específica do GitHub, com as permissões do seu usuário. O código será executado apenas após confirmação. Não há sudo, nem instalação forçada de extensões no navegador. O browser precisa ativá-la manualmente.",
                value(plan,"destination"))
        } else {
            "Remove somente a integração do AppImage Grab que o RedClaw instalou e que não foi modificada. Os aplicativos gerenciados pelo Gear Lever ou Shelly são preservados. Remova a extensão manualmente no navegador.".to_string()
        };
        let label = gtk::Label::new(Some(&details));
        label.set_selectable(true);
        label.set_wrap(true);
        label.set_xalign(0.0);
        area.append(&label);
        let approval = gtk::CheckButton::with_label(
            "Autorizo baixar esta revisão e executar seu instalador com minha conta.");
        if !remove { area.append(&approval); }
        let ui = self.clone();
        dialog.connect_response(move |dialog, response| {
            if response == gtk::ResponseType::Accept {
                if !remove && !approval.is_active() {
                    ui.busy.set(false);
                    ui.notify("É necessário aprovar a execução do instalador antes de continuar.");
                    dialog.close();
                    return;
                }
                let args = if let Some(plan) = &plan {
                    vec!["appimage-grab-install".into(), "--revision".into(),
                        value(plan,"latest_revision").into(),
                        "--yes".into(), "--approve-code".into()]
                } else {
                    vec!["appimage-grab-uninstall".into(), "--yes".into()]
                };
                ui.status.set_text(if remove {
                    "Removendo os arquivos gerenciados do AppImage Grab…"
                } else {
                    "Instalando bridge e preparando extensão para o navegador…"
                });
                let after = ui.clone();
                background(move || backend(&args), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(data) => {
                            after.notify(if remove {
                                "Bridge removido; retire também a extensão do navegador."
                            } else {
                                "Bridge instalado. Abra o guia e ative a extensão no navegador."
                            });
                            if !remove && !value(&data,"guide").is_empty() {
                                let file = gtk::gio::File::for_path(value(&data,"guide"));
                                let _ = gtk::gio::AppInfo::launch_default_for_uri(
                                    &file.uri(), None::<&gtk::gio::AppLaunchContext>);
                            }
                            after.discover();
                        }
                        Err(err) => {
                            after.notify(&format!("AppImage Grab: {err}"));
                            after.discover();
                        }
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn discover(&self) {
        Self::clear(&self.projects);
        Self::heading(&self.projects, "Meus projetos",
            "Aplicativos independentes. Instalação de releases AppImage disponíveis, sem misturar suas interfaces ao RedClaw.");
        let upcoming = gtk::ListBox::new();
        upcoming.set_selection_mode(gtk::SelectionMode::None);
        upcoming.add_css_class("boxed-list");
        let mopivo = adw::ActionRow::builder().title("Mopivo")
            .subtitle("Wallpapers · Em planejamento. Aplicativo standalone, sem release Linux para instalar.").build();
        upcoming.append(&mopivo);
        self.projects.append(&upcoming);
        Self::heading(&self.projects, "Navegadores", "Extensões de navegador integradas aos gerenciadores Linux.");
        self.refresh_appimage_grab();
        Self::heading(&self.projects, "Outros aplicativos", "Repositórios com releases AppImage verificáveis.");
        let ui = self.clone();
        background(|| backend(&["projects-discover".into()]), move |result| {
            match result {
                Ok(data) => {
                    let add_row = gtk::Box::new(gtk::Orientation::Horizontal, 8);
                    let entry = gtk::Entry::new();
                    entry.set_placeholder_text(Some("Repositório público: zonaro/nome"));
                    entry.set_hexpand(true);
                    let button = gtk::Button::with_label("Adicionar à lista");
                    let register_ui = ui.clone();
                    let selected_repo = entry.clone();
                    button.connect_clicked(move |_| register_ui.register_project(selected_repo.text().to_string()));
                    add_row.append(&entry);
                    add_row.append(&button);
                    ui.projects.append(&add_row);
                    if data["projects"].as_array().is_some_and(|items| items.is_empty()) {
                        ui.projects.append(&gtk::Label::new(Some(
                            "Nenhum projeto marcado com redclaw-hub. Adicione essa topic nos repositórios que deseja distribuir.")));
                    }
                    let list = gtk::ListBox::new();
                    list.add_css_class("boxed-list");
                    list.set_selection_mode(gtk::SelectionMode::None);
                    for repo in data["projects"].as_array().into_iter().flatten() {
                        let name = value(repo,"id").to_owned();
                        let status = value(repo,"status");
                        let subtitle = format!("{} · {} · {}",
                            value(repo,"description"), value(repo,"type"), status_label(status));
                        let row = adw::ActionRow::builder()
                            .title(value(repo,"name")).subtitle(subtitle.as_str()).build();
                        let url = value(repo,"url").to_owned();
                        if url.starts_with("https://github.com/zonaro/") {
                            let open = gtk::Button::with_label("GitHub");
                            open.connect_clicked(move |_| {
                                let _ = gtk::gio::AppInfo::launch_default_for_uri(
                                    &url, None::<&gtk::gio::AppLaunchContext>);
                            });
                            row.add_suffix(&open);
                        }
                        if matches!(status,"not_installed" | "installed") {
                            let install = gtk::Button::with_label(
                                if status == "installed" { "Atualizar" } else { "Instalar" });
                            let current = ui.clone();
                            let slug = name.clone();
                            install.connect_clicked(move |_| current.prepare_project(slug.clone(), false));
                            row.add_suffix(&install);
                        }
                        if status == "installed" {
                            let remove = gtk::Button::with_label("Remover");
                            let current = ui.clone();
                            remove.connect_clicked(move |_| current.prepare_project(name.clone(), true));
                            row.add_suffix(&remove);
                        }
                        list.append(&row);
                    }
                    ui.projects.append(&list);
                }
                Err(err) => ui.notify(&format!("GitHub: {err}")),
            }
        });
    }
    fn prepare_project(&self, name: String, remove: bool) {
        if self.busy.replace(true) { return; }
        if remove {
            self.confirm_project(name, true, None);
        } else {
            let ui = self.clone();
            background(move || backend(&["projects-plan".into(), "--repo".into(), name.clone()]),
                move |result| match result {
                    Ok(plan) => ui.confirm_project(value(&plan,"id").to_owned(), false, Some(plan)),
                    Err(err) => {
                        ui.busy.set(false);
                        ui.notify(&format!("Este projeto não possui AppImage instalável: {err}"));
                    }
                });
        }
    }
    fn confirm_project(&self, name: String, remove: bool, plan: Option<Value>) {
        let title = if remove { "Remover projeto?" } else { "Instalar AppImage deste projeto?" };
        let dialog = gtk::Dialog::with_buttons(Some(title), Some(&self.window),
            gtk::DialogFlags::MODAL, &[
                ("Cancelar", gtk::ResponseType::Cancel),
                (if remove { "Remover" } else { "Instalar" }, gtk::ResponseType::Accept),
            ]);
        dialog.set_default_size(520,-1);
        let area = dialog.content_area();
        area.set_spacing(10);
        area.set_margin_top(15);
        area.set_margin_bottom(15);
        area.set_margin_start(15);
        area.set_margin_end(15);
        let detail = if let Some(plan) = &plan {
            format!("Repositório: {}\nRelease: {}\nArquivo: {}\nSHA-256: {}\n\nO checksum verifica a integridade, não a confiabilidade do publicador.",
                    value(plan,"repo"), value(plan,"tag"), value(plan,"asset"), value(plan,"sha256"))
        } else {
            format!("Remover a instalação do projeto {name} gerenciada pelo RedClaw? Arquivos modificados serão protegidos.")
        };
        let label = gtk::Label::new(Some(&detail));
        label.set_wrap(true);
        label.set_selectable(true);
        label.set_xalign(0.0);
        area.append(&label);
        let approval = gtk::CheckButton::with_label("Autorizo baixar e instalar este executável do GitHub.");
        if !remove { area.append(&approval); }
        let ui = self.clone();
        dialog.connect_response(move |dialog, response| {
            if response == gtk::ResponseType::Accept {
                if !remove && !approval.is_active() {
                    ui.busy.set(false);
                    ui.notify("Autorize o download antes de instalar.");
                    dialog.close();
                    return;
                }
                let args = if remove {
                    vec!["projects-uninstall".into(),"--repo".into(),name.clone(),"--yes".into()]
                } else {
                    let plan = plan.as_ref().expect("install requires prior plan");
                    vec!["projects-install".into(),"--repo".into(),name.clone(),
                        "--tag".into(),value(plan,"tag").into(),
                        "--sha256".into(),value(plan,"sha256").into(),
                        "--yes".into(),"--approve-download".into()]
                };
                let after = ui.clone();
                background(move || backend(&args), move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Projeto atualizado."); after.discover(); }
                        Err(err) => after.notify(&format!("Não foi possível instalar o projeto: {err}")),
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }
    fn register_project(&self, repo: String) {
        if self.busy.replace(true) { return; }
        let repo = repo.trim().to_owned();
        let dialog = gtk::Dialog::with_buttons(Some("Registrar projeto?"),
            Some(&self.window), gtk::DialogFlags::MODAL,
            &[("Cancelar",gtk::ResponseType::Cancel),("Registrar",gtk::ResponseType::Accept)]);
        let text = gtk::Label::new(Some(&format!(
            "Adicionar {} à lista local? Isso não altera o repositório no GitHub.",repo)));
        text.set_wrap(true);
        text.set_margin_top(16);
        text.set_margin_bottom(16);
        text.set_margin_start(16);
        text.set_margin_end(16);
        dialog.content_area().append(&text);
        let ui = self.clone();
        dialog.connect_response(move |dialog,response| {
            if response == gtk::ResponseType::Accept {
                let args = vec!["projects-register".into(),"--repo".into(),repo.clone(),"--yes".into()];
                let after = ui.clone();
                background(move || backend(&args),move |result| {
                    after.busy.set(false);
                    match result {
                        Ok(_) => { after.notify("Projeto adicionado à lista."); after.discover(); }
                        Err(err) => after.notify(&format!("Falha ao adicionar projeto: {err}")),
                    }
                });
            } else { ui.busy.set(false); }
            dialog.close();
        });
        dialog.present();
    }

}


#[derive(Clone)]
enum Target { Gnome, File(String) }
impl Target {
    fn label(&self) -> String {
        match self { Self::Gnome => "GNOME".into(), Self::File(fm) => fm.clone() }
    }
    fn args(&self, slug: &str, op: Operation,
            install_deps: bool, download: bool, admin: bool) -> Vec<String> {
        let command = match (self, op) {
            (Self::Gnome, Operation::Install) => "gnome-install",
            (Self::Gnome, Operation::Remove) => "gnome-uninstall",
            (Self::Gnome, Operation::Enable) => "gnome-enable",
            (Self::Gnome, Operation::Disable) => "gnome-disable",
            (Self::Gnome, Operation::Adopt) => "gnome-install",
            (Self::File(_), Operation::Install) => "install",
            (Self::File(_), Operation::Remove) => "uninstall",
            (Self::File(_), Operation::Enable) => "enable",
            (Self::File(_), Operation::Disable) => "disable",
            (Self::File(_), Operation::Adopt) => "adopt",
        };
        let mut args = vec![command.into()];
        if let Self::File(fm) = self { args.extend(["--fm".into(), fm.clone()]); }
        args.extend(["--slug".into(), slug.into(), "--yes".into()]);
        if install_deps && matches!((self, op), (Self::File(_), Operation::Install)) {
            args.push("--install-deps".into());
        }
        if download && matches!((self, op), (Self::Gnome, Operation::Install)) {
            args.push("--approve-download".into());
        }
        if admin && matches!(self, Self::Gnome)
            && matches!(op, Operation::Install | Operation::Remove) {
            args.push("--allow-privileged".into());
        }
        args
    }
}
#[derive(Copy, Clone, PartialEq, Eq)]
enum Operation { Install, Remove, Enable, Disable, Adopt }
fn status_label(status: &str) -> &str {
    match status {
        "not_installed" => "Não instalado",
        "installed" => "Instalado",
        "disabled" => "Desativado",
        "external" | "external_disabled" => "Instalação externa",
        "modified" => "Arquivos modificados",
        _ => status,
    }
}
fn scrolled(container: &gtk::Box) -> gtk::ScrolledWindow {
    let scroll = gtk::ScrolledWindow::new();
    scroll.set_vexpand(true);
    let box_ = gtk::Box::new(gtk::Orientation::Vertical, 14);
    box_.set_margin_top(24);
    box_.set_margin_bottom(24);
    box_.set_margin_start(24);
    box_.set_margin_end(24);
    box_.append(container);
    scroll.set_child(Some(&box_));
    scroll
}
fn main() {
    let app = Application::builder().application_id("br.com.redclaw.Launcher").build();
    app.connect_activate(|app| {
        let window = ApplicationWindow::builder().application(app)
            .title("RedClaw File Tools").default_width(940).default_height(720).build();
        let overlay = adw::ToastOverlay::new();
        let layout = gtk::Box::new(gtk::Orientation::Vertical, 0);
        let header = adw::HeaderBar::new();
        let refresh = gtk::Button::from_icon_name("view-refresh-symbolic");
        header.pack_end(&refresh);
        let language = gtk::ComboBoxText::new();
        for (id, title) in [("pt","PT-BR"), ("en","EN"), ("es","ES"), ("fr","FR"), ("de","DE")] {
            language.append(Some(id), title);
        }
        let locale = std::env::var("LANG").unwrap_or_default().to_lowercase();
        language.set_active_id(Some(if locale.starts_with("pt") { "pt" }
            else if locale.starts_with("es") { "es" } else if locale.starts_with("fr") { "fr" }
            else if locale.starts_with("de") { "de" } else { "en" }));
        header.pack_end(&language);
        layout.append(&header);
        let switcher = gtk::StackSwitcher::new();
        switcher.set_halign(gtk::Align::Center);
        layout.append(&switcher);
        let stack = gtk::Stack::new();
        stack.set_vexpand(true);
        let files = gtk::Box::new(gtk::Orientation::Vertical, 12);
        let files_view = gtk::Box::new(gtk::Orientation::Vertical, 12);
        let search = gtk::SearchEntry::new();
        search.set_placeholder_text(Some("Buscar extensões…"));
        let filter = gtk::ComboBoxText::new();
        filter.append(Some("all"), "Todas");
        filter.append(Some("recommended"), "Recomendadas");
        filter.append(Some("installed"), "Instaladas");
        filter.set_active_id(Some("all"));
        let file_toolbar = gtk::Box::new(gtk::Orientation::Horizontal, 8);
        search.set_hexpand(true);
        file_toolbar.append(&search);
        file_toolbar.append(&filter);
        files_view.append(&file_toolbar);
        files_view.append(&files);
        let gnome = gtk::Box::new(gtk::Orientation::Vertical, 12);
        let projects = gtk::Box::new(gtk::Orientation::Vertical, 12);
        let scrcpy = gtk::Box::new(gtk::Orientation::Vertical, 12);
        stack.add_titled(&scrolled(&files_view), Some("files"), "Arquivos");
        stack.add_titled(&scrolled(&gnome), Some("gnome"), "GNOME");
        stack.add_titled(&scrolled(&projects), Some("projects"), "Projetos");
        stack.add_titled(&scrolled(&scrcpy), Some("scrcpy"), "Android");
        switcher.set_stack(Some(&stack));
        layout.append(&stack);
        let status = gtk::Label::new(Some("Carregando…"));
        status.set_margin_top(8);
        status.set_margin_bottom(8);
        layout.append(&status);
        overlay.set_child(Some(&layout));
        window.set_content(Some(&overlay));
        let ui = Ui {
            window: window.clone(), overlay, status, files, gnome, projects, scrcpy,
            inventory: Rc::new(RefCell::new(None)),
            selected_manager: Rc::new(RefCell::new(String::new())),
            search: search.clone(), filter: filter.clone(), language: language.clone(),
            busy: Rc::new(Cell::new(false)),
        };
        let search_ui = ui.clone();
        search.connect_search_changed(move |_| search_ui.render_files());
        let filter_ui = ui.clone();
        filter.connect_changed(move |_| filter_ui.render_files());
        let language_ui = ui.clone();
        language.connect_changed(move |combo| {
            let Some(code) = combo.active_id() else { return; };
            let ui = language_ui.clone();
            ui.apply_language();
            let args = vec!["language".into(), "--set".into(), code.to_string()];
            background(move || backend(&args), move |result| match result {
                Ok(_) => ui.refresh(),
                Err(err) => ui.notify(&format!("Idioma: {err}")),
            });
        });
        let refresh_ui = ui.clone();
        refresh.connect_clicked(move |_| {
            refresh_ui.refresh();
            refresh_ui.discover();
            refresh_ui.refresh_scrcpy();
        });
        ui.apply_language();
        ui.refresh();
        ui.discover();
        ui.refresh_scrcpy();
        window.present();
    });
    app.run();
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn python_cli_file_tool_contract() {
        let args = Target::File("nautilus".into())
            .args("foo", Operation::Install, true, false, false);
        assert_eq!(args, ["install", "--fm", "nautilus", "--slug", "foo",
                          "--yes", "--install-deps"]);
    }
    #[test]
    fn python_cli_gnome_contract() {
        let args = Target::Gnome.args("notes", Operation::Install, false, true, true);
        assert_eq!(args, ["gnome-install", "--slug", "notes", "--yes",
                          "--approve-download", "--allow-privileged"]);
    }
    #[test]
    fn status_is_user_facing() {
        assert_eq!(tr("pt", "not_installed"), "Não instalado");
        assert_eq!(tr("en", "not_installed"), "Not installed");
        assert_eq!(tr("es", "install"), "Instalar");
        assert_eq!(status_label("not_installed"), "Não instalado");
        assert_eq!(status_label("modified"), "Arquivos modificados");
    }
}
