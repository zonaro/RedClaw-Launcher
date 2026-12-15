//! RedClaw Launcher native GNOME interface.
//! The existing Python JSON CLI is the installation authority.  No scripts
//! from discovered repositories are executed by this client.
use adw::gtk;
use adw::prelude::*;
use adw::{glib, Application, ApplicationWindow};
use serde_json::Value;
use std::cell::RefCell;
use std::path::PathBuf;
use std::process::Command;
use std::rc::Rc;
use std::sync::mpsc;
use std::thread;
use std::time::Duration;

fn value<'a>(item: &'a Value, key: &str) -> &'a str {
    item.get(key).and_then(Value::as_str).unwrap_or("")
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
    inventory: Rc<RefCell<Option<Value>>>,
    selected_manager: Rc<RefCell<String>>,
}

impl Ui {
    fn notify(&self, message: &str) {
        self.status.set_text(message);
        self.overlay.add_toast(adw::Toast::new(message));
    }
    fn refresh(&self) {
        self.status.set_text("Consultando instalações locais…");
        let ui = self.clone();
        background(|| backend(&["inventory".into()]), move |result| match result {
            Ok(data) => {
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
        Self::heading(&self.files, "Extensões de arquivos",
            "Ferramentas do Nautilus e outros gerenciadores, instaladas pelo backend Python.");
        let inventory = self.inventory.borrow();
        let Some(data) = inventory.as_ref() else { return; };
        let managers = data["file_managers"].as_array();
        let choices = gtk::Box::new(gtk::Orientation::Horizontal, 6);
        if let Some(managers) = managers {
            if self.selected_manager.borrow().is_empty() {
                let preferred = managers.iter().find(|m| value(m, "id") == "nautilus")
                    .or_else(|| managers.first());
                if let Some(first) = preferred {
                    *self.selected_manager.borrow_mut() = value(first, "id").into();
                }
            }
            for manager in managers {
                let id = value(manager, "id").to_owned();
                let button = gtk::Button::with_label(value(manager, "name"));
                if id == *self.selected_manager.borrow() {
                    button.add_css_class("suggested-action");
                }
                let ui = self.clone();
                button.connect_clicked(move |_| {
                    *ui.selected_manager.borrow_mut() = id.clone();
                    ui.render_files();
                });
                choices.append(&button);
            }
        }
        self.files.append(&choices);
        let fm = self.selected_manager.borrow().clone();
        let list = gtk::ListBox::new();
        list.set_selection_mode(gtk::SelectionMode::None);
        list.add_css_class("boxed-list");
        let mut count = 0;
        if let Some(entries) = data["extensions"].as_array() {
            for item in entries {
                let support = value(&item["compatibility"][fm.as_str()], "support");
                let status = value(&item["compatibility"][fm.as_str()], "status");
                if support == "unsupported" { continue; }
                let title = value(item, "name");
                let category = value(item, "category");
                let subtitle = format!("{category} · {support} · {}", status_label(status));
                let row = adw::ActionRow::builder().title(title).subtitle(subtitle.as_str()).build();
                let slug = value(item, "id").to_string();
                let protected = matches!(status, "external" | "external_disabled" | "modified");
                if !protected {
                    if status == "not_installed" || status == "installed" {
                        self.action_button(&row, if status == "installed" { "Atualizar" } else { "Instalar" },
                            Target::File(fm.clone()), slug.clone(), Operation::Install);
                    }
                    if matches!(status, "installed" | "disabled") {
                        self.action_button(&row, if status == "disabled" { "Ativar" } else { "Desativar" },
                            Target::File(fm.clone()), slug.clone(),
                            if status == "disabled" { Operation::Enable } else { Operation::Disable });
                        self.action_button(&row, "Remover", Target::File(fm.clone()), slug.clone(), Operation::Remove);
                    }
                }
                if matches!(status, "external" | "external_disabled") && fm == "nautilus" {
                    self.action_button(&row, "Importar", Target::File(fm.clone()), slug, Operation::Adopt);
                }
                list.append(&row);
                count += 1;
            }
        }
        if count == 0 {
            let message = gtk::Label::new(Some("Nenhuma ferramenta compatível detectada."));
            self.files.append(&message);
        } else { self.files.append(&list); }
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
            let subtitle = format!("{} · {} · {}", value(addon, "kind"),
                value(addon, "repo"), status_label(status));
            let row = adw::ActionRow::builder()
                .title(value(addon, "name")).subtitle(subtitle.as_str()).build();
            let protected = matches!(status, "external" | "modified");
            if detected && !protected {
                if matches!(status, "not_installed" | "installed") {
                    self.action_button(&row, if status == "installed" { "Atualizar" } else { "Instalar" },
                        Target::Gnome, slug.clone(), Operation::Install);
                }
                if matches!(status, "installed" | "disabled") {
                    self.action_button(&row, if status == "disabled" { "Ativar" } else { "Desativar" },
                        Target::Gnome, slug.clone(),
                        if status == "disabled" { Operation::Enable } else { Operation::Disable });
                    self.action_button(&row, "Remover", Target::Gnome, slug, Operation::Remove);
                }
            }
            list.append(&row);
        }
        self.gnome.append(&list);
    }
    fn action_button(&self, row: &adw::ActionRow, title: &str,
                     target: Target, slug: String, operation: Operation) {
        let button = gtk::Button::with_label(title);
        let ui = self.clone();
        button.connect_clicked(move |_| ui.prepare(target.clone(), slug.clone(), operation));
        row.add_suffix(&button);
    }
    fn prepare(&self, target: Target, slug: String, operation: Operation) {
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
                Err(err) => ui.notify(&format!("Não foi possível planejar: {err}")),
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
                blocked = !unresolved.is_empty() || !conflicts.is_empty() || !external.is_empty();
                if !missing.is_empty() {
                    let notice = gtk::Label::new(Some(&format!("Dependências ausentes: {missing:?}")));
                    notice.set_wrap(true);
                    content.append(&notice);
                    content.append(&deps_check);
                }
                if blocked {
                    content.append(&gtk::Label::new(Some(
                        "Há conflitos, ferramentas externas ou dependências não resolvidas; instalação bloqueada.")));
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
                    dialog.close();
                    return;
                }
                if operation == Operation::Install && matches!(target, Target::Gnome)
                    && plan.as_ref().map(|p| p["privileged_required"] == true).unwrap_or(false)
                    && !admin_check.is_active() {
                    ui.notify("É necessário autorizar as etapas administrativas.");
                    dialog.close();
                    return;
                }
                let args = target.args(&slug, operation, deps_check.is_active(),
                                       download_check.is_active(), admin_check.is_active());
                ui.status.set_text("Executando operação…");
                let after = ui.clone();
                background(move || backend(&args), move |result| match result {
                    Ok(_) => { after.notify("Operação concluída."); after.refresh(); }
                    Err(err) => after.notify(&format!("Erro: {err}")),
                });
            }
            dialog.close();
        });
        dialog.present();
    }
    fn discover(&self) {
        self.status.set_text("Buscando projetos com topic redclaw-hub…");
        let ui = self.clone();
        background(discover_repositories, move |result| {
            Ui::clear(&ui.projects);
            Ui::heading(&ui.projects, "Repositórios RedClaw",
                "Descoberta automática via GitHub Topic redclaw-hub, restrita a zonaro. A instalação requer um adaptador de pacote validado.");
            match result {
                Ok(repos) if repos.is_empty() => {
                    ui.projects.append(&gtk::Label::new(Some(
                        "Nenhum repositório com a topic redclaw-hub foi encontrado.")));
                }
                Ok(repos) => {
                    let list = gtk::ListBox::new();
                    list.add_css_class("boxed-list");
                    list.set_selection_mode(gtk::SelectionMode::None);
                    for repo in repos {
                        let title = value(&repo, "name");
                        let desc = value(&repo, "description");
                        let url = value(&repo, "html_url").to_string();
                        let row = adw::ActionRow::builder().title(title).subtitle(desc).build();
                        let button = gtk::Button::with_label("GitHub");
                        button.connect_clicked(move |_| {
                            let _ = gtk::gio::AppInfo::launch_default_for_uri(
                                &url, None::<&gtk::gio::AppLaunchContext>);
                        });
                        row.add_suffix(&button);
                        list.append(&row);
                    }
                    ui.projects.append(&list);
                }
                Err(err) => ui.projects.append(&gtk::Label::new(Some(&format!(
                    "Não foi possível consultar o GitHub: {err}")))),
            }
        });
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
fn discover_repositories() -> Result<Vec<Value>, String> {
    // Only repos owned by zonaro: do not trust arbitrary GitHub search matches.
    let output = Command::new("curl")
        .args(["--fail", "--silent", "--show-error", "--max-time", "15",
               "-H", "User-Agent: redclaw-launcher",
               "-H", "Accept: application/vnd.github+json",
               "--get", "--data-urlencode",
               "q=user:zonaro topic:redclaw-hub archived:false",
               "--data-urlencode", "per_page=100",
               "https://api.github.com/search/repositories"])
        .output().map_err(|e| e.to_string())?;
    if !output.status.success() { return Err("GitHub indisponível ou limite da API atingido".into()); }
    let body: Value = serde_json::from_slice(&output.stdout).map_err(|e| e.to_string())?;
    Ok(body["items"].as_array().into_iter().flatten()
        .filter(|repo| value(&repo["owner"], "login") == "zonaro")
        .cloned().collect())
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
        layout.append(&header);
        let switcher = gtk::StackSwitcher::new();
        switcher.set_halign(gtk::Align::Center);
        layout.append(&switcher);
        let stack = gtk::Stack::new();
        stack.set_vexpand(true);
        let files = gtk::Box::new(gtk::Orientation::Vertical, 12);
        let gnome = gtk::Box::new(gtk::Orientation::Vertical, 12);
        let projects = gtk::Box::new(gtk::Orientation::Vertical, 12);
        stack.add_titled(&scrolled(&files), Some("files"), "Arquivos");
        stack.add_titled(&scrolled(&gnome), Some("gnome"), "GNOME");
        stack.add_titled(&scrolled(&projects), Some("projects"), "GitHub");
        switcher.set_stack(Some(&stack));
        layout.append(&stack);
        let status = gtk::Label::new(Some("Carregando…"));
        status.set_margin_top(8);
        status.set_margin_bottom(8);
        layout.append(&status);
        overlay.set_child(Some(&layout));
        window.set_content(Some(&overlay));
        let ui = Ui {
            window: window.clone(), overlay, status, files, gnome, projects,
            inventory: Rc::new(RefCell::new(None)),
            selected_manager: Rc::new(RefCell::new(String::new())),
        };
        let refresh_ui = ui.clone();
        refresh.connect_clicked(move |_| { refresh_ui.refresh(); refresh_ui.discover(); });
        ui.refresh();
        ui.discover();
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
        assert_eq!(status_label("not_installed"), "Não instalado");
        assert_eq!(status_label("modified"), "Arquivos modificados");
    }
}
