use rust_xlsxwriter::{Format, Workbook};
use serde::Serialize;
use sqlparser::ast::{
    ColumnOption, Expr, SetExpr, Statement, TableConstraint, UnaryOperator, Value,
};
use sqlparser::dialect::MySqlDialect;
use sqlparser::parser::Parser;
use std::collections::{HashMap, HashSet};
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use tauri::Manager;

const CANCELLED: &str = "转换已取消";
const MARKDOWN_LIMIT: u64 = 200;
const EXCEL_LIMIT: u64 = 1_048_575;

#[derive(Clone, Serialize)]
struct Column {
    name: String,
    #[serde(rename = "type")]
    data_type: String,
}

#[derive(Clone, Serialize)]
struct Table {
    name: String,
    columns: Vec<Column>,
    pk: Vec<String>,
    rows: u64,
    #[serde(skip_serializing_if = "Option::is_none")]
    csv_file: Option<String>,
}

#[derive(Clone, Serialize)]
struct Export {
    output_dir: PathBuf,
    schema: Vec<Table>,
    rows: u64,
    files: Vec<String>,
    warnings: Vec<String>,
}

#[derive(Clone, Serialize)]
pub struct Status {
    state: &'static str,
    progress: u8,
    message: String,
    result: Option<Export>,
}

struct Job {
    cancelled: AtomicBool,
    status: Mutex<Status>,
}

#[derive(Default)]
pub struct SqlJobs(Mutex<Option<Arc<Job>>>);

impl Job {
    fn new() -> Self {
        Self {
            cancelled: AtomicBool::new(false),
            status: Mutex::new(Status {
                state: "running",
                progress: 0,
                message: "读取 SQL 文件".into(),
                result: None,
            }),
        }
    }

    fn check(&self) -> Result<(), String> {
        if self.cancelled.load(Ordering::Relaxed) {
            Err(CANCELLED.into())
        } else {
            Ok(())
        }
    }

    fn update(&self, progress: u8, message: &str) {
        if let Ok(mut status) = self.status.lock() {
            status.progress = progress;
            status.message = message.into();
        }
    }
}

#[tauri::command]
pub async fn start_sql<R: tauri::Runtime>(
    app: tauri::AppHandle<R>,
    jobs: tauri::State<'_, SqlJobs>,
    source: PathBuf,
    destination: Option<PathBuf>,
    formats: Vec<String>,
) -> Result<Status, String> {
    if !source.is_absolute()
        || !source.is_file()
        || !source
            .extension()
            .and_then(|extension| extension.to_str())
            .is_some_and(|extension| {
                extension.eq_ignore_ascii_case("sql") || extension.eq_ignore_ascii_case("txt")
            })
    {
        return Err("请选择本机 SQL 或 TXT 文件".into());
    }
    if formats
        .iter()
        .any(|format| !matches!(format.as_str(), "csv" | "excel" | "markdown" | "html"))
    {
        return Err("包含不支持的导出格式".into());
    }
    let destination = match destination {
        Some(path) if path.is_absolute() && path.is_dir() => path,
        Some(_) => return Err("请选择本机输出目录".into()),
        None => app
            .path()
            .document_dir()
            .map_err(|error| error.to_string())?
            .join("HXY 工具箱")
            .join("SQL 转换"),
    };
    let mut current = jobs.0.lock().map_err(|_| "无法读取 SQL 任务")?;
    if current
        .as_ref()
        .and_then(|job| job.status.lock().ok())
        .is_some_and(|status| status.state == "running")
    {
        return Err("已有 SQL 转换在运行".into());
    }
    let job = Arc::new(Job::new());
    let initial = job.status.lock().map_err(|_| "无法创建 SQL 任务")?.clone();
    *current = Some(Arc::clone(&job));
    tauri::async_runtime::spawn_blocking(move || {
        let result = convert(&source, &destination, &formats, &job);
        if let Ok(mut status) = job.status.lock() {
            match result {
                Ok(result) => {
                    status.state = "completed";
                    status.progress = 100;
                    status.message = "导出完成".into();
                    status.result = Some(result);
                }
                Err(message) => {
                    status.state = if message == CANCELLED {
                        "cancelled"
                    } else {
                        "failed"
                    };
                    status.message = message;
                }
            }
        }
    });
    Ok(initial)
}

#[tauri::command]
pub fn sql_status(jobs: tauri::State<'_, SqlJobs>) -> Result<Option<Status>, String> {
    let current = jobs.0.lock().map_err(|_| "无法读取 SQL 任务")?;
    current
        .as_ref()
        .map(|job| {
            job.status
                .lock()
                .map(|status| status.clone())
                .map_err(|_| "无法读取 SQL 任务".into())
        })
        .transpose()
}

#[tauri::command]
pub fn cancel_sql(jobs: tauri::State<'_, SqlJobs>) -> Result<(), String> {
    let current = jobs.0.lock().map_err(|_| "无法读取 SQL 任务")?;
    if let Some(job) = current.as_ref() {
        job.cancelled.store(true, Ordering::Relaxed);
    }
    Ok(())
}

#[tauri::command]
pub fn open_sql_output(jobs: tauri::State<'_, SqlJobs>) -> Result<(), String> {
    let current = jobs.0.lock().map_err(|_| "无法读取 SQL 任务")?;
    let job = current.as_ref().ok_or("没有可打开的导出目录")?;
    let status = job.status.lock().map_err(|_| "无法读取 SQL 任务")?;
    let path = &status
        .result
        .as_ref()
        .ok_or("没有可打开的导出目录")?
        .output_dir;
    if !path.is_dir() {
        return Err("导出目录已移动或删除".into());
    }
    let program = if cfg!(target_os = "windows") {
        "explorer.exe"
    } else if cfg!(target_os = "macos") {
        "open"
    } else {
        "xdg-open"
    };
    std::process::Command::new(program)
        .arg(path)
        .spawn()
        .map_err(|error| error.to_string())?;
    Ok(())
}

// Read one statement at a time; semicolons inside literals, identifiers and comments are data.
fn scan(
    source: File,
    size: u64,
    job: &Job,
    mut handle: impl FnMut(&str) -> Result<(), String>,
) -> Result<(), String> {
    let mut bytes = BufReader::with_capacity(64 * 1024, source)
        .bytes()
        .peekable();
    let mut statement = Vec::new();
    let mut quote = None;
    let mut read = 0u64;
    while let Some(byte) = bytes.next() {
        let byte = byte.map_err(io_error)?;
        read += 1;
        if read.is_multiple_of(65_536) {
            job.check()?;
            job.update(
                ((read.min(size) as u128 * 75) / size.max(1) as u128) as u8,
                "解析建表与数据",
            );
        }
        if let Some(delimiter) = quote {
            statement.push(byte);
            if (byte == b'\\' && delimiter != b'`')
                || (byte == delimiter
                    && matches!(bytes.peek(), Some(Ok(next)) if *next == delimiter))
            {
                statement.push(
                    bytes
                        .next()
                        .ok_or("SQL 字符串在转义字符处中断")?
                        .map_err(io_error)?,
                );
                read += 1;
            } else if byte == delimiter {
                quote = None;
            }
            continue;
        }

        match byte {
            b'\'' | b'"' | b'`' => {
                quote = Some(byte);
                statement.push(byte);
            }
            b';' => {
                handle(statement_text(&statement)?)?;
                statement.clear();
            }
            b'#' | b'-' if byte == b'#' || matches!(bytes.peek(), Some(Ok(b'-'))) => {
                for next in bytes.by_ref() {
                    read += 1;
                    if read.is_multiple_of(65_536) {
                        job.check()?;
                    }
                    if next.map_err(io_error)? == b'\n' {
                        break;
                    }
                }
                statement.push(b'\n');
            }
            b'/' if matches!(bytes.peek(), Some(Ok(b'*'))) => {
                bytes.next();
                read += 1;
                let (mut star, mut closed) = (false, false);
                for next in bytes.by_ref() {
                    let next = next.map_err(io_error)?;
                    read += 1;
                    if read.is_multiple_of(65_536) {
                        job.check()?;
                    }
                    if star && next == b'/' {
                        closed = true;
                        break;
                    }
                    star = next == b'*';
                }
                if !closed {
                    return Err("SQL 文件含有未闭合的注释".into());
                }
                statement.push(b' ');
            }
            _ => statement.push(byte),
        }
    }
    if quote.is_some() {
        return Err("SQL 文件含有未闭合的字符串或标识符".into());
    }
    handle(statement_text(&statement)?)
}

fn statement_text(bytes: &[u8]) -> Result<&str, String> {
    std::str::from_utf8(bytes)
        .map(|sql| sql.trim_start_matches('\u{feff}').trim())
        .map_err(|_| "SQL 文件应使用 UTF-8 编码".into())
}

fn io_error(error: io::Error) -> String {
    format!("无法读写文件：{error}")
}

fn object_name(name: &sqlparser::ast::ObjectName) -> String {
    name.0
        .iter()
        .map(|part| part.value.as_str())
        .collect::<Vec<_>>()
        .join(".")
}

fn literal(value: Expr) -> Result<Option<String>, String> {
    use Value::*;
    Ok(match value {
        Expr::Value(Null) => None,
        Expr::Value(
            Number(value, _)
            | SingleQuotedString(value)
            | DoubleQuotedString(value)
            | NationalStringLiteral(value),
        ) => Some(value),
        Expr::Value(Boolean(value)) => Some(if value { "1" } else { "0" }.into()),
        Expr::Value(HexStringLiteral(value)) => Some(format!("0x{}", value.to_ascii_lowercase())),
        Expr::UnaryOp {
            op: UnaryOperator::Plus | UnaryOperator::Minus,
            ref expr,
        } if matches!(expr.as_ref(), Expr::Value(Number(..))) => Some(value.to_string()),
        other => return Err(format!("INSERT 只支持字面值，无法转换 {other}")),
    })
}

fn safe_name(name: &str, limit: usize, forbidden: &str, used: &mut HashSet<String>) -> String {
    let clean: String = name
        .chars()
        .map(|ch| {
            if ch.is_control() || forbidden.contains(ch) {
                '_'
            } else {
                ch
            }
        })
        .collect();
    let base = clean.trim_matches([' ', '.', '\'']);
    let base = if base.is_empty() { "表" } else { base };
    let mut index = 1;
    loop {
        let suffix = if index == 1 {
            String::new()
        } else {
            format!("_{index}")
        };
        let mut candidate: String = base.chars().take(limit - suffix.len()).collect();
        candidate.push_str(&suffix);
        let device = candidate
            .split('.')
            .next()
            .unwrap_or_default()
            .to_ascii_uppercase();
        if matches!(
            device.as_str(),
            "CON" | "NUL" | "PRN" | "AUX" | "CONIN$" | "CONOUT$"
        ) || device
            .strip_prefix("COM")
            .or_else(|| device.strip_prefix("LPT"))
            .is_some_and(|n| {
                matches!(
                    n,
                    "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "¹" | "²" | "³"
                )
            })
        {
            candidate.pop();
            candidate.insert(0, '_');
        }
        if used.insert(candidate.to_lowercase()) {
            return candidate;
        }
        index += 1;
    }
}

fn read_dump(
    source: File,
    size: u64,
    spool: &Path,
    job: &Job,
) -> Result<(Vec<Table>, Vec<String>), String> {
    let mut tables: Vec<Table> = Vec::new();
    let mut lookup = HashMap::new();
    let mut ignored = 0u64;
    // Keep a bounded number of writers open for dumps with many small INSERTs.
    let mut writers: HashMap<usize, BufWriter<File>> = HashMap::new();
    scan(source, size, job, |sql| {
        job.check()?;
        if sql.is_empty() {
            return Ok(());
        }
        let keywords: Vec<_> = sql
            .split_ascii_whitespace()
            .take(2)
            .map(str::to_ascii_uppercase)
            .collect();
        if !matches!(keywords.as_slice(), [first, second] if (first == "CREATE" && (second == "TABLE" || second == "TEMPORARY")) || first == "INSERT")
        {
            ignored += 1;
            return Ok(());
        }
        let mut parsed = Parser::parse_sql(&MySqlDialect {}, sql)
            .map_err(|error| format!("SQL 语法错误：{error}"))?;
        match parsed.pop() {
            Some(Statement::CreateTable(create)) => {
                let name = object_name(&create.name);
                let key = name.to_lowercase();
                if lookup.contains_key(&key) || create.columns.is_empty() || create.query.is_some()
                {
                    return Err(format!("无法导入表 {name} 的定义"));
                }
                let mut pk: Vec<_> = create
                    .columns
                    .iter()
                    .filter(|column| {
                        column.options.iter().any(|option| {
                            matches!(
                                option.option,
                                ColumnOption::Unique {
                                    is_primary: true,
                                    ..
                                }
                            )
                        })
                    })
                    .map(|column| column.name.value.clone())
                    .collect();
                for constraint in create.constraints {
                    if let TableConstraint::PrimaryKey { columns, .. } = constraint {
                        pk.extend(columns.into_iter().map(|column| column.value));
                    }
                }
                let columns = create
                    .columns
                    .into_iter()
                    .map(|column| Column {
                        name: column.name.value,
                        data_type: column.data_type.to_string(),
                    })
                    .collect();
                File::create(spool.join(tables.len().to_string())).map_err(io_error)?;
                lookup.insert(key, tables.len());
                tables.push(Table {
                    name,
                    columns,
                    pk,
                    rows: 0,
                    csv_file: None,
                });
            }
            Some(Statement::Insert(insert)) => {
                let name = object_name(&insert.table_name);
                let index = *lookup
                    .get(&name.to_lowercase())
                    .ok_or_else(|| format!("缺少表 {name} 的 CREATE TABLE 定义"))?;
                let table = &mut tables[index];
                let order = if insert.columns.is_empty() {
                    (0..table.columns.len()).collect::<Vec<_>>()
                } else {
                    insert
                        .columns
                        .iter()
                        .map(|column| {
                            table
                                .columns
                                .iter()
                                .position(|item| item.name.eq_ignore_ascii_case(&column.value))
                                .ok_or_else(|| format!("表 {name} 中没有字段 {}", column.value))
                        })
                        .collect::<Result<Vec<_>, _>>()?
                };
                if order.iter().copied().collect::<HashSet<_>>().len() != order.len() {
                    return Err(format!("表 {name} 的 INSERT 中存在重复字段"));
                }
                let Some(SetExpr::Values(values)) = insert.source.map(|query| *query.body) else {
                    return Err(format!("表 {name} 的 INSERT 必须使用 VALUES"));
                };
                if writers.len() >= 32 && !writers.contains_key(&index) {
                    for (_, mut writer) in writers.drain() {
                        writer.flush().map_err(io_error)?;
                    }
                }
                let file = match writers.entry(index) {
                    std::collections::hash_map::Entry::Occupied(entry) => entry.into_mut(),
                    std::collections::hash_map::Entry::Vacant(entry) => {
                        let file = OpenOptions::new()
                            .append(true)
                            .open(spool.join(index.to_string()))
                            .map_err(io_error)?;
                        entry.insert(BufWriter::new(file))
                    }
                };
                for values in values.rows {
                    job.check()?;
                    if values.len() != order.len() {
                        return Err(format!("表 {name} 的字段数与数据列数不一致"));
                    }
                    let mut row = vec![None; table.columns.len()];
                    for (position, value) in order.iter().zip(values) {
                        row[*position] = literal(value)?;
                    }
                    serde_json::to_writer(&mut *file, &row).map_err(|error| error.to_string())?;
                    writeln!(file).map_err(io_error)?;
                    table.rows += 1;
                }
            }
            _ => ignored += 1,
        }
        Ok(())
    })?;
    for (_, mut writer) in writers {
        writer.flush().map_err(io_error)?;
    }
    if tables.is_empty() {
        return Err("没有找到可转换的 CREATE TABLE 定义".into());
    }
    let warnings = if ignored == 0 {
        Vec::new()
    } else {
        vec![format!("已跳过 {ignored} 条非建表或插入语句")]
    };
    Ok((tables, warnings))
}

fn html(value: &str) -> String {
    value
        .replace('&', "&amp;")
        .replace('<', "&lt;")
        .replace('>', "&gt;")
        .replace('"', "&quot;")
        .replace('\'', "&#39;")
}

fn markdown(value: &str) -> String {
    html(value)
        .replace('\\', "\\\\")
        .replace('|', "\\|")
        .replace(['\r', '\n'], "<br>")
}

fn html_row(
    out: &mut impl Write,
    tag: &str,
    cells: impl Iterator<Item = String>,
) -> io::Result<()> {
    write!(out, "<tr>")?;
    for cell in cells {
        write!(out, "<{tag}>{cell}</{tag}>")?;
    }
    writeln!(out, "</tr>")
}

fn markdown_row(out: &mut impl Write, cells: impl Iterator<Item = String>) -> io::Result<()> {
    write!(out, "|")?;
    for cell in cells {
        write!(out, " {cell} |")?;
    }
    writeln!(out)
}

fn export_tables(
    stage: &Path,
    spool: &Path,
    tables: &mut [Table],
    warnings: &mut Vec<String>,
    formats: &[String],
    job: &Job,
) -> Result<Vec<String>, String> {
    let contains = |format: &str| formats.iter().any(|item| item == format);
    let mut files = vec!["schema.json".to_string()];
    let mut create_document =
        |file: &str, format: &str| -> Result<Option<BufWriter<File>>, String> {
            if !contains(format) {
                return Ok(None);
            }
            files.push(file.into());
            Ok(Some(BufWriter::new(
                File::create(stage.join(file)).map_err(io_error)?,
            )))
        };
    let mut html_file = create_document("导出.html", "html")?;
    let mut markdown_file = create_document("导出.md", "markdown")?;
    if let Some(file) = html_file.as_mut() {
        writeln!(file, "<!doctype html><html lang=\"zh-CN\"><meta charset=\"utf-8\"><title>SQL 导出</title><style>body{{font:15px system-ui;margin:2rem}}table{{border-collapse:collapse}}td,th{{border:1px solid #ddd;padding:.45rem;white-space:pre-wrap}}</style><h1>SQL 导出</h1>").map_err(io_error)?;
    }
    if let Some(file) = markdown_file.as_mut() {
        writeln!(file, "# SQL 导出\n").map_err(io_error)?;
    }
    let mut workbook = contains("excel").then(Workbook::new);
    let heading_format = Format::new().set_bold().set_background_color(0xF4E9DE);
    if contains("csv") {
        fs::create_dir(stage.join("csv")).map_err(io_error)?;
    }
    let mut csv_names = HashSet::new();
    let mut sheet_names = HashSet::new();
    let total = tables.len();

    for (index, table) in tables.iter_mut().enumerate() {
        job.check()?;
        job.update(
            77 + (index * 19 / total) as u8,
            &format!("导出表 {}", table.name),
        );
        let mut csv_file = if contains("csv") {
            let name = safe_name(&table.name, 75, "<>:\"/\\|?*", &mut csv_names);
            let relative = format!("csv/{name}.csv");
            let mut file = File::create(stage.join(&relative)).map_err(io_error)?;
            file.write_all(b"\xef\xbb\xbf").map_err(io_error)?;
            table.csv_file = Some(relative.clone());
            files.push(relative);
            let mut writer = csv::Writer::from_writer(file);
            writer
                .write_record(table.columns.iter().map(|column| &column.name))
                .map_err(|error| error.to_string())?;
            Some(writer)
        } else {
            None
        };
        let mut shortened = false;
        let sheet = if let Some(book) = workbook.as_mut() {
            if table.columns.len() > 16_384 {
                return Err(format!("表 {} 超过 Excel 列上限", table.name));
            }
            let name = safe_name(&table.name, 31, "[]:*?/\\", &mut sheet_names);
            let sheet = book.add_worksheet_with_constant_memory();
            sheet
                .set_name(name)
                .and_then(|sheet| sheet.set_freeze_panes(1, 0))
                .map_err(|error| error.to_string())?;
            for (column, value) in table.columns.iter().enumerate() {
                let name = excel_text(&value.name, &mut shortened);
                sheet
                    .write_string_with_format(0, column as u16, name, &heading_format)
                    .map_err(|error| error.to_string())?;
            }
            Some(sheet)
        } else {
            None
        };
        if let Some(file) = html_file.as_mut() {
            writeln!(file, "<h2>{}</h2><table><thead>", html(&table.name)).map_err(io_error)?;
            html_row(
                file,
                "th",
                table.columns.iter().map(|column| html(&column.name)),
            )
            .map_err(io_error)?;
            writeln!(file, "</thead><tbody>").map_err(io_error)?;
        }
        if let Some(file) = markdown_file.as_mut() {
            writeln!(file, "\n## {}\n", markdown(&table.name)).map_err(io_error)?;
            markdown_row(
                file,
                table.columns.iter().map(|column| markdown(&column.name)),
            )
            .map_err(io_error)?;
            markdown_row(file, table.columns.iter().map(|_| "---".to_owned())).map_err(io_error)?;
        }

        if csv_file.is_some() || html_file.is_some() || markdown_file.is_some() || sheet.is_some() {
            let source =
                BufReader::new(File::open(spool.join(index.to_string())).map_err(io_error)?);
            let mut sheet = sheet;
            if sheet.is_some() && table.rows > EXCEL_LIMIT {
                warnings.push(format!("表 {} 超过 Excel 行上限，已截断工作表", table.name));
            }
            let limit = if csv_file.is_some() || html_file.is_some() {
                usize::MAX
            } else if sheet.is_some() {
                EXCEL_LIMIT as usize
            } else {
                MARKDOWN_LIMIT as usize
            };
            for (row_index, record) in source.lines().take(limit).enumerate() {
                job.check()?;
                let row_index = row_index as u64;
                let row: Vec<Option<String>> = serde_json::from_str(&record.map_err(io_error)?)
                    .map_err(|error| error.to_string())?;
                let cells = || row.iter().map(|cell| cell.as_deref().unwrap_or(""));
                if let Some(file) = csv_file.as_mut() {
                    file.write_record(cells())
                        .map_err(|error| error.to_string())?;
                }
                if let Some(file) = html_file.as_mut() {
                    html_row(file, "td", cells().map(html)).map_err(io_error)?;
                }
                if let Some(file) = markdown_file
                    .as_mut()
                    .filter(|_| row_index < MARKDOWN_LIMIT)
                {
                    markdown_row(file, cells().map(markdown)).map_err(io_error)?;
                }
                if let Some(sheet) = sheet.as_deref_mut().filter(|_| row_index < EXCEL_LIMIT) {
                    for (column, value) in row.iter().enumerate() {
                        if let Some(value) = value {
                            sheet
                                .write_string(
                                    row_index as u32 + 1,
                                    column as u16,
                                    excel_text(value, &mut shortened),
                                )
                                .map_err(|error| error.to_string())?;
                        }
                    }
                }
            }
        }
        if shortened {
            warnings.push(format!(
                "表 {} 的 Excel 数据有控制字符或超长内容，已清理或截断",
                table.name
            ));
        }
        if let Some(file) = csv_file.as_mut() {
            file.flush().map_err(io_error)?;
        }
        if let Some(file) = html_file.as_mut() {
            writeln!(file, "</tbody></table>").map_err(io_error)?;
        }
        if let Some(file) = markdown_file
            .as_mut()
            .filter(|_| table.rows > MARKDOWN_LIMIT)
        {
            writeln!(
                file,
                "\n仅展示前 {MARKDOWN_LIMIT} 行，共 {} 行。\n",
                table.rows
            )
            .map_err(io_error)?;
        }
    }
    if let Some(file) = html_file.as_mut() {
        writeln!(file, "</html>").map_err(io_error)?;
        file.flush().map_err(io_error)?;
    }
    if let Some(file) = markdown_file.as_mut() {
        file.flush().map_err(io_error)?;
    }
    if let Some(mut book) = workbook {
        job.check()?;
        job.update(97, "写入 Excel 工作簿");
        book.save(stage.join("导出.xlsx"))
            .map_err(|error| error.to_string())?;
        files.push("导出.xlsx".into());
    }
    Ok(files)
}

fn excel_text(value: &str, shortened: &mut bool) -> String {
    let mut units = 0;
    let mut text = String::new();
    for ch in value.chars() {
        if (ch.is_control() && !matches!(ch, '\t' | '\n' | '\r'))
            || matches!(ch, '\u{fffe}' | '\u{ffff}')
        {
            *shortened = true;
            continue;
        }
        units += ch.len_utf16();
        if units > 32_767 {
            *shortened = true;
            break;
        }
        text.push(ch);
    }
    text
}

fn convert(
    source: &Path,
    destination: &Path,
    formats: &[String],
    job: &Job,
) -> Result<Export, String> {
    let file = File::open(source).map_err(io_error)?;
    let size = file.metadata().map_err(io_error)?.len();
    let spool = tempfile::tempdir().map_err(io_error)?;
    let (mut tables, mut warnings) = read_dump(file, size, spool.path(), job)?;
    fs::create_dir_all(destination).map_err(io_error)?;
    let stage = tempfile::Builder::new()
        .prefix(".hxy-sql-")
        .tempdir_in(destination)
        .map_err(io_error)?;
    let files = export_tables(
        stage.path(),
        spool.path(),
        &mut tables,
        &mut warnings,
        formats,
        job,
    )?;
    let schema = tables.iter().map(|table| serde_json::json!({"name": table.name, "columns": table.columns, "pk": table.pk, "rows": table.rows, "csv_file": table.csv_file})).collect::<Vec<_>>();
    let mut schema_file =
        BufWriter::new(File::create(stage.path().join("schema.json")).map_err(io_error)?);
    serde_json::to_writer_pretty(&mut schema_file, &schema).map_err(|error| error.to_string())?;
    schema_file.flush().map_err(io_error)?;
    drop(schema_file);
    job.check()?;
    let source_name = source
        .file_stem()
        .and_then(|name| name.to_str())
        .unwrap_or("SQL");
    let name = safe_name(source_name, 60, "<>:\"/\\|?*", &mut HashSet::new());
    let suffix = stage
        .path()
        .file_name()
        .and_then(|name| name.to_str())
        .and_then(|name| name.strip_prefix(".hxy-sql-"))
        .ok_or("无法生成输出目录名")?;
    let output_dir = destination.join(format!(
        "{name}_{}_{suffix}",
        chrono::Local::now().format("%Y%m%d_%H%M%S")
    ));
    if output_dir.exists() {
        return Err("本次输出目录已存在，请重试".into());
    }
    fs::rename(stage.path(), &output_dir).map_err(io_error)?;
    let rows = tables.iter().map(|table| table.rows).sum();
    Ok(Export {
        output_dir,
        schema: tables,
        rows,
        files,
        warnings,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_dump_and_exports_all_formats_without_executing_sql() {
        let root = tempfile::tempdir().unwrap();
        let source = root.path().join("样例.sql");
        fs::write(&source, r#"-- comment ';
CREATE TABLE `记录` (`id` int, `code` varchar(20), `文本` text, `bytes` blob, PRIMARY KEY (`id`), KEY idx (`code`)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
INSERT INTO `记录` (`id`,`code`,`文本`,`bytes`) VALUES (1,'001','中文; 注释 /* 保留 */ \'引号\'\n新行',X'00ff'), (2,'=1+1','<script>',NULL);
INSERT INTO `记录` (`id`, `文本`) VALUES (3,'O''Brien');
DROP TABLE `记录`;"#).unwrap();
        let result = convert(
            &source,
            root.path(),
            &[
                "csv".into(),
                "excel".into(),
                "markdown".into(),
                "html".into(),
            ],
            &Job::new(),
        )
        .unwrap();
        assert_eq!(result.rows, 3);
        assert_eq!(result.schema[0].pk, ["id"]);
        let csv = fs::read(result.output_dir.join("csv/记录.csv")).unwrap();
        assert!(csv.starts_with(b"\xef\xbb\xbf"));
        let rows = csv::Reader::from_reader(&csv[3..])
            .records()
            .collect::<Result<Vec<_>, _>>()
            .unwrap();
        assert_eq!(&rows[0][3], "0x00ff");
        assert_eq!(&rows[0][2], "中文; 注释 /* 保留 */ '引号'\n新行");
        assert_eq!(&rows[2][2], "O'Brien");
        assert!(fs::read_to_string(result.output_dir.join("导出.html"))
            .unwrap()
            .contains("&lt;script&gt;"));
        assert!(result.output_dir.join("导出.xlsx").is_file());
        assert!(!result.output_dir.join("database.db").exists());
    }

    #[test]
    fn preserves_interleaved_inserts_across_writer_evictions() {
        let root = tempfile::tempdir().unwrap();
        let source = root.path().join("input.sql");
        let mut dump = String::new();
        for i in 0..35 {
            dump.push_str(&format!("CREATE TABLE t{i} (n int);"));
        }
        for n in 0..3 {
            for i in 0..35 {
                dump.push_str(&format!("INSERT INTO t{i} VALUES ({n});"));
            }
        }
        fs::write(&source, dump).unwrap();
        let result = convert(&source, root.path(), &["csv".into()], &Job::new()).unwrap();
        assert_eq!(result.rows, 105);
        for i in 0..35 {
            let csv = result.output_dir.join(format!("csv/t{i}.csv"));
            let text = fs::read_to_string(csv).unwrap();
            assert_eq!(text.lines().skip(1).collect::<Vec<_>>(), ["0", "1", "2"]);
        }
    }

    #[test]
    fn rejects_incomplete_values_and_honors_cancellation() {
        let root = tempfile::tempdir().unwrap();
        let source = root.path().join("input.sql");
        fs::write(
            &source,
            "CREATE TABLE t (a int, b text); INSERT INTO t VALUES (1);",
        )
        .unwrap();
        assert!(convert(&source, root.path(), &[], &Job::new())
            .err()
            .unwrap()
            .contains("字段数"));
        fs::write(&source, "CREATE TABLE t (a int); INSERT INTO t VALUES (1);").unwrap();
        let job = Job::new();
        job.cancelled.store(true, Ordering::Relaxed);
        assert_eq!(
            convert(&source, root.path(), &[], &job).err().as_deref(),
            Some(CANCELLED)
        );
        assert_eq!(fs::read_dir(root.path()).unwrap().count(), 1);
    }
}
