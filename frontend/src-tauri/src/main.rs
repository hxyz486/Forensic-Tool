#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod sql;
mod timestamp;

use tauri::Manager;

#[tauri::command]
async fn convert_timestamp(
    value: String,
    input_type: String,
    timezone_name: String,
) -> Result<serde_json::Value, String> {
    timestamp::convert_timestamp(value, input_type, timezone_name)
}

fn configure<R: tauri::Runtime>(builder: tauri::Builder<R>) -> tauri::Builder<R> {
    builder
        .plugin(tauri_plugin_dialog::init())
        .manage(backend::LocalBackend::default())
        .manage(sql::SqlJobs::default())
        .invoke_handler(tauri::generate_handler![
            backend::start_local_backend,
            convert_timestamp,
            sql::start_sql,
            sql::sql_status,
            sql::cancel_sql,
            sql::open_sql_output,
        ])
}

fn main() {
    configure(
        tauri::Builder::default().plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        })),
    )
    .run(tauri::generate_context!())
    .expect("could not start HXY Toolbox");
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::{json, Value};
    use std::time::{Duration, Instant};
    use tauri::{ipc, test, webview::InvokeRequest, WebviewWindowBuilder};

    #[test]
    fn desktop_ipc_converts_timestamp_and_exports_sql() {
        let app = configure(test::mock_builder())
            .build(test::mock_context(test::noop_assets()))
            .unwrap();
        let window = WebviewWindowBuilder::new(&app, "main", Default::default())
            .build()
            .unwrap();
        let invoke = |command: &str, args| {
            test::get_ipc_response(
                &window,
                InvokeRequest {
                    cmd: command.into(),
                    callback: ipc::CallbackFn(0),
                    error: ipc::CallbackFn(1),
                    url: "http://tauri.localhost".parse().unwrap(),
                    body: ipc::InvokeBody::Json(args),
                    headers: Default::default(),
                    invoke_key: test::INVOKE_KEY.into(),
                },
            )
            .unwrap()
            .deserialize::<Value>()
            .unwrap()
        };
        let timestamp = invoke(
            "convert_timestamp",
            json!({"value": "0", "inputType": "apple", "timezoneName": "UTC+08:00"}),
        );
        assert_eq!(timestamp["local"], "2001-01-01T08:00:00+08:00");

        let dir = tempfile::tempdir().unwrap();
        let source = dir.path().join("demo.sql");
        std::fs::write(
            &source,
            "CREATE TABLE demo (id int); INSERT INTO demo VALUES (1), (2);",
        )
        .unwrap();
        let initial = invoke(
            "start_sql",
            json!({"source": source, "destination": dir.path(), "formats": ["csv"]}),
        );
        assert_eq!(initial["state"], "running");
        let deadline = Instant::now() + Duration::from_secs(5);
        let result = loop {
            let status = invoke("sql_status", json!({}));
            if status["state"] == "completed" {
                break status["result"].clone();
            }
            assert_eq!(status["state"], "running", "{status}");
            assert!(
                Instant::now() < deadline,
                "timed out waiting for SQL export"
            );
            std::thread::sleep(Duration::from_millis(10));
        };
        assert_eq!(result["rows"], 2);
        let output = std::path::Path::new(result["output_dir"].as_str().unwrap());
        assert!(output.join("csv/demo.csv").is_file());
        assert!(output.join("schema.json").is_file());
    }
}
