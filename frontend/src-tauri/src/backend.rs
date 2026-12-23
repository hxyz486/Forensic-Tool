use serde::Deserialize;
use std::fs::{self, File};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};
use tauri::Manager;

#[derive(Default)]
pub struct LocalBackend(Arc<Mutex<Option<BackendProcess>>>);

struct BackendProcess {
    child: Child,
    base_url: String,
}

impl Drop for BackendProcess {
    fn drop(&mut self) {
        // Closing the pipe requests a Uvicorn shutdown, including the existing tool cleanup hooks.
        drop(self.child.stdin.take());
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            if !matches!(self.child.try_wait(), Ok(None)) {
                return;
            }
            std::thread::sleep(Duration::from_millis(35));
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
    }
}

#[derive(Deserialize)]
struct Ready {
    base_url: String,
}

fn workspace() -> Result<PathBuf, String> {
    let executable = std::env::current_exe().map_err(|error| error.to_string())?;
    executable
        .ancestors()
        .find(|dir| {
            dir.join("scripts/desktop_backend.py").is_file()
                && dir.join("backend/app/main.py").is_file()
        })
        .map(Path::to_path_buf)
        .ok_or_else(|| "找不到开发工作区。请运行 Windows 安装程序或从源码工作区启动。".into())
}

fn spawn_backend(profile: &Path, resources: &Path) -> Result<BackendProcess, String> {
    let installed = cfg!(feature = "distribution");
    let root = if installed {
        resources.join("engine")
    } else {
        workspace()?
    };
    let startup = tempfile::tempdir().map_err(|error| error.to_string())?;
    let ready = startup.path().join("ready.json");
    let parent = profile.parent().ok_or("找不到桌面应用数据目录")?;
    fs::create_dir_all(parent).map_err(|error| error.to_string())?;
    let log_path = parent.join("backend.log");
    let log = File::create(&log_path).map_err(|error| error.to_string())?;
    let venv = if cfg!(windows) {
        root.join("venv/Scripts/python.exe")
    } else {
        root.join("venv/bin/python")
    };
    let python = if installed {
        let interpreter = root.join("python/python.exe");
        if !interpreter.is_file() || !root.join("scripts/desktop_backend.py").is_file() {
            return Err("安装目录缺少工具组件，请运行完整的 Windows 安装程序。".into());
        }
        interpreter
    } else if venv.is_file() {
        venv
    } else if cfg!(windows) {
        PathBuf::from("python.exe")
    } else {
        PathBuf::from("python3")
    };
    let mut command = Command::new(python);
    if installed {
        command
            .arg("-I")
            .arg("-X")
            .arg("utf8")
            .env("HXY_DESKTOP_DATA", parent.join("workspace"));
    }
    command
        .arg("-B")
        .arg(root.join("scripts/desktop_backend.py"))
        .arg(&ready)
        .arg(profile)
        .current_dir(&root)
        .env("PYTHONIOENCODING", "utf-8")
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::from(log));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let child = command
        .spawn()
        .map_err(|error| format!("无法启动工具服务。请检查 Python 和 requirements.txt。{error}"))?;
    let mut process = BackendProcess {
        child,
        base_url: String::new(),
    };
    let deadline = Instant::now() + Duration::from_secs(30);
    while Instant::now() < deadline {
        if process
            .child
            .try_wait()
            .map_err(|error| error.to_string())?
            .is_some()
        {
            break;
        }
        if let Ok(data) = fs::read(&ready) {
            let ready: Ready = serde_json::from_slice(&data).map_err(|_| "无法读取工具服务地址")?;
            process.base_url = ready.base_url;
            return Ok(process);
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    Err(format!(
        "工具服务启动失败。请检查 Python 依赖。日志位于 {}",
        log_path.display()
    ))
}

#[tauri::command]
pub async fn start_local_backend<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    backend: tauri::State<'_, LocalBackend>,
) -> Result<String, String> {
    let state = Arc::clone(&backend.0);
    let profile = app
        .path()
        .app_local_data_dir()
        .map_err(|error| error.to_string())?
        .join("backend.json");
    let resources = app
        .path()
        .resource_dir()
        .map_err(|error| error.to_string())?;
    tauri::async_runtime::spawn_blocking(move || {
        let mut state = state.lock().map_err(|_| "无法读取工具服务状态")?;
        if let Some(process) = state.as_mut() {
            if process
                .child
                .try_wait()
                .map_err(|error| error.to_string())?
                .is_none()
            {
                return Ok(process.base_url.clone());
            }
        }
        let process = spawn_backend(&profile, &resources)?;
        let address = process.base_url.clone();
        *state = Some(process);
        Ok(address)
    })
    .await
    .map_err(|error| error.to_string())?
}
