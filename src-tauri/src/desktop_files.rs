//! Narrow, user-invoked desktop file operations; no shell command interpolation.
use serde::Serialize;
use std::{fs, io::{Read, Write}, path::{Path, PathBuf}, sync::{Mutex, atomic::{AtomicU64, Ordering}}, time::{Duration, Instant}};

#[derive(Debug, Serialize)]
pub struct FileResult {
    status: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    path: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    name: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    text_bytes: Option<Vec<u8>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    byte_length: Option<u64>,
}
impl FileResult {
    fn cancelled() -> Self { Self { status: "cancelled", path: None, name: None, text_bytes: None, byte_length: None } }
    fn at(status: &'static str, path: &Path) -> Result<Self, String> {
        let value = path.to_str().ok_or("文件路径含有无法显示的字符，请改用有效的 Unicode 路径。")?;
        Ok(Self { status, path: Some(value.into()), name: path.file_name().and_then(|v| v.to_str()).map(str::to_owned), text_bytes: None, byte_length: None })
    }
}

fn export_filename(filename: &str, extension: &str) -> Result<String, String> {
    if !matches!(extension, "txt" | "json" | "srt" | "vtt") { return Err("不支持此导出格式。".into()); }
    let basename = filename.rsplit(['/', '\\']).next().unwrap_or("");
    let stem = basename.strip_suffix(&format!(".{extension}")).unwrap_or(basename);
    let mut clean: String = stem.chars().map(|c| if c.is_control() || "<>:\"/\\|?*".contains(c) { '_' } else { c }).take(160).collect();
    clean = clean.trim_matches([' ', '.']).to_owned();
    if clean.is_empty() { clean = "听见-导出".into(); }
    let device = clean.split('.').next().unwrap_or("").to_ascii_uppercase();
    if matches!(device.as_str(), "CON" | "PRN" | "AUX" | "NUL") ||
        (device.len() == 4 && (device.starts_with("COM") || device.starts_with("LPT")) && matches!(device.as_bytes()[3], b'1'..=b'9')) {
        clean.insert(0, '_');
    }
    Ok(format!("{clean}.{extension}"))
}

static TEMP_SEQUENCE: AtomicU64 = AtomicU64::new(0);

fn write_export(path: &Path, bytes: &[u8]) -> Result<(), String> {
    let parent = path.parent().ok_or("保存目标缺少有效目录。")?;
    // The target is never truncated before the complete sibling is durable.
    let mut temporary = None;
    for _ in 0..16 {
        let tick = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default().as_nanos();
        let name = format!(".soundquill-{}-{tick}-{}.tmp", std::process::id(), TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed));
        let candidate = parent.join(name);
        match fs::OpenOptions::new().write(true).create_new(true).open(&candidate) {
            Ok(file) => { temporary = Some((candidate, file)); break; }
            Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(error) => return Err(format!("无法在所选目录写入导出文件（{}）：{error}", parent.display())),
        }
    }
    let (temporary, mut file) = temporary.ok_or("无法建立导出临时文件，请重试。")?;
    let written = file.write_all(bytes).and_then(|_| file.sync_all());
    drop(file);
    let result = written.and_then(|_| fs::rename(&temporary, path));
    if let Err(error) = result {
        let _ = fs::remove_file(&temporary); // Only the file this call created.
        return Err(format!("导出未保存（{}）：{error}", path.display()));
    }
    Ok(())
}

fn local_path(value: &str) -> Result<PathBuf, String> {
    let path = PathBuf::from(value);
    if value.is_empty() || value.contains('\0') || !path.is_absolute() || value.starts_with("\\\\") || value.starts_with("//") {
        return Err("请选择有效的本机绝对文件路径；不操作网络共享。".into());
    }
    Ok(path)
}

/// Accept only the first file in a recent operating system drop, once.
#[derive(Default)]
pub struct DroppedFile(Mutex<Option<(PathBuf, Instant)>>);

impl DroppedFile {
    pub fn record(&self, path: Option<PathBuf>) {
        if let Ok(mut selected) = self.0.lock() {
            *selected = path.map(|path| (path, Instant::now()));
        }
    }

    fn take(&self, path: &Path) -> bool {
        let Ok(mut selected) = self.0.lock() else { return false; };
        if selected.as_ref().is_some_and(|(previous, time)| previous == path && time.elapsed() <= Duration::from_secs(5)) {
            selected.take();
            return true;
        }
        false
    }
}

fn selected_file(path: &Path, english: bool) -> Result<FileResult, String> {
    let metadata = fs::metadata(path).map_err(|_| if english { "Could not access the selected file." } else { "无法读取所选文件。" })?;
    if !metadata.is_file() || metadata.len() == 0 {
        return Err(if english { "Choose a non-empty local file." } else { "请选择非空的本机文件。" }.into());
    }
    let extension = path.extension().and_then(|value| value.to_str()).unwrap_or_default().to_ascii_lowercase();
    let mut result = FileResult::at("selected", path)?;
    match extension.as_str() {
        "mp4" | "mkv" | "mov" | "mp3" | "wav" => {
            result.byte_length = Some(metadata.len());
        }
        "txt" | "md" | "srt" | "vtt" => {
            // Read only the explicitly selected text file, with the same byte ceiling as web import.
            const TEXT_LIMIT: u64 = 16 * 1024 * 1024;
            let mut bytes = Vec::new();
            fs::File::open(path).and_then(|file| file.take(TEXT_LIMIT + 1).read_to_end(&mut bytes))
                .map_err(|_| if english { "Could not read the selected text file." } else { "无法读取所选文字文件。" })?;
            if bytes.len() as u64 > TEXT_LIMIT {
                return Err(if english { "The text file exceeds the 16 MiB import limit." } else { "文字来源超过 16 MiB 保护上限。" }.into());
            }
            result.path = None;
            result.text_bytes = Some(bytes);
        }
        _ => return Err(if english { "Choose a supported media, subtitle or text file." } else { "请选择支持的音视频、字幕或文本文件。" }.into()),
    }
    Ok(result)
}

#[tauri::command]
pub async fn native_open_dropped_file(dropped: tauri::State<'_, DroppedFile>, path: String, locale: Option<String>) -> Result<FileResult, String> {
    let path = local_path(&path)?;
    let english = locale.as_deref() == Some("en");
    if !dropped.take(&path) {
        return Err(if english { "Drop the file again or use Choose file." } else { "请重新拖入或选择文件。" }.into());
    }
    tauri::async_runtime::spawn_blocking(move || selected_file(&path, english)).await
        .map_err(|_| if english { "Could not open the dropped file." } else { "无法打开拖入的文件。" })?
}

#[cfg(windows)]
async fn native_call<F>(window: tauri::WebviewWindow, operation: F) -> Result<FileResult, String>
where F: FnOnce(isize) -> Result<FileResult, String> + Send + 'static {
    let owner = window.hwnd().map_err(|_| "无法获取当前窗口，请重新打开应用。")?.0 as isize;
    // A dedicated STA owns each modal dialog and its COM objects.
    tauri::async_runtime::spawn_blocking(move || {
        let _apartment = windows::Apartment::new()?;
        operation(owner)
    }).await.map_err(|_| "Windows 文件操作未能完成，请重试。")?
}

#[tauri::command]
pub async fn native_save_export(window: tauri::WebviewWindow, filename: String, extension: String, bytes: Vec<u8>) -> Result<FileResult, String> {
    let filename = export_filename(&filename, &extension)?;
    if bytes.len() > 64 * 1024 * 1024 { return Err("导出内容超过当前桌面保存上限 64 MiB。".into()); }
    #[cfg(windows)] { native_call(window, move |owner| windows::save(owner, &filename, &extension, &bytes)).await }
    #[cfg(not(windows))] { let _ = (window, filename, bytes); Err("当前系统不支持 Windows 原生保存。".into()) }
}

#[tauri::command]
pub async fn native_pick_media(window: tauri::WebviewWindow, locale: Option<String>) -> Result<FileResult, String> {
    #[cfg(windows)] { native_call(window, move |owner| windows::pick(owner, locale.as_deref() == Some("en"))).await }
    #[cfg(not(windows))] { let _ = (window, locale); Err("当前系统不支持 Windows 原生文件选择。".into()) }
}

#[tauri::command]
pub async fn native_reveal_file(window: tauri::WebviewWindow, path: String) -> Result<FileResult, String> {
    let path = local_path(&path)?;
    #[cfg(windows)] { native_call(window, move |_| windows::reveal(&path)).await }
    #[cfg(not(windows))] { let _ = (window, path); Err("当前系统不支持 Windows 文件定位。".into()) }
}

#[tauri::command]
pub async fn native_copy_path(window: tauri::WebviewWindow, path: String) -> Result<FileResult, String> {
    let path = local_path(&path)?;
    #[cfg(windows)] { native_call(window, move |owner| windows::copy_path(owner, &path)).await }
    #[cfg(not(windows))] { let _ = (window, path); Err("当前系统不支持 Windows 路径复制。".into()) }
}

#[tauri::command]
pub async fn native_trash_file(window: tauri::WebviewWindow, path: String) -> Result<FileResult, String> {
    let path = local_path(&path)?;
    #[cfg(windows)] { native_call(window, move |owner| windows::trash(owner, &path)).await }
    #[cfg(not(windows))] { let _ = (window, path); Err("当前系统不支持 Windows 回收站操作。".into()) }
}

#[cfg(windows)]
mod windows {
    use super::*;
    use std::{ffi::{c_void, OsString}, os::windows::{ffi::OsStringExt, fs::MetadataExt}, ptr::{null, null_mut}, sync::atomic::{AtomicBool, AtomicI32, AtomicU32}};
    use windows_sys::{core::{GUID, HRESULT}, Win32::{Foundation::*, System::{Com::*, DataExchange::*, Memory::*}, UI::{Controls::Dialogs::*, Shell::*, WindowsAndMessaging::*}}};

    pub struct Apartment;
    impl Apartment {
        pub fn new() -> Result<Self, String> {
            checked(unsafe { CoInitializeEx(null(), COINIT_APARTMENTTHREADED as u32) }, "Windows 文件服务初始化失败")?;
            Ok(Self)
        }
    }
    impl Drop for Apartment { fn drop(&mut self) { unsafe { CoUninitialize(); } } }
    fn wide(value: &str) -> Vec<u16> { value.encode_utf16().chain(Some(0)).collect() }
    fn checked(value: HRESULT, message: &str) -> Result<(), String> {
        if value < 0 { Err(format!("{message}（Windows 0x{:08X}）。", value as u32)) } else { Ok(()) }
    }
    fn recycle_checked(value: HRESULT) -> Result<(), String> {
        let message = match value as u32 {
            0x80270036 => "此位置不支持系统回收，已阻止永久删除，记录保留",
            0x80270037 => "原文件超过系统回收站允许的大小，未回收，记录保留",
            0x80270038 => "原路径过长，系统无法回收，记录保留",
            0x8027003A => "系统回收站不可用，未回收，记录保留",
            0x80070005 => "没有回收此文件的权限，记录保留",
            0x80070020 => "文件正在被其他程序使用，未回收，记录保留",
            _ => "文件未能移至系统回收站，记录保留",
        };
        checked(value, message)
    }
    fn dialog_path(buffer: &[u16]) -> Result<PathBuf, String> {
        let end = buffer.iter().position(|v| *v == 0).ok_or("系统返回的文件路径过长。")?;
        let value = OsString::from_wide(&buffer[..end]);
        local_path(value.to_str().ok_or("文件路径含有无法显示的字符。")?)
    }
    fn dialog_cancel() -> Result<FileResult, String> {
        let error = unsafe { CommDlgExtendedError() };
        if error == 0 { Ok(FileResult::cancelled()) } else { Err(format!("无法打开文件对话框（Windows 0x{error:08X}）。")) }
    }
    pub fn save(owner: isize, filename: &str, extension: &str, bytes: &[u8]) -> Result<FileResult, String> {
        let initial = wide(filename);
        let mut buffer = vec![0u16; 32768];
        buffer[..initial.len()].copy_from_slice(&initial);
        let filter = wide(&format!("{} 文件 (*.{extension})\0*.{extension}\0", extension.to_ascii_uppercase()));
        let title = wide("保存导出文件");
        let extension = wide(extension);
        let mut dialog = OPENFILENAMEW { lStructSize: std::mem::size_of::<OPENFILENAMEW>() as u32,
            hwndOwner: owner as HWND, lpstrFilter: filter.as_ptr(), nFilterIndex: 1,
            lpstrFile: buffer.as_mut_ptr(), nMaxFile: buffer.len() as u32, lpstrTitle: title.as_ptr(),
            lpstrDefExt: extension.as_ptr(), Flags: OFN_EXPLORER | OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | OFN_OVERWRITEPROMPT,
            ..Default::default() };
        if unsafe { GetSaveFileNameW(&mut dialog) } == 0 { return dialog_cancel(); }
        let path = dialog_path(&buffer)?;
        write_export(&path, bytes)?;
        FileResult::at("saved", &path)
    }
    pub fn pick(owner: isize, english: bool) -> Result<FileResult, String> {
        let mut buffer = vec![0u16; 32768];
        let label = if english { "Audio, video, subtitles, and text" } else { "音频、视频、字幕和文本" };
        let filter = wide(&format!("{label}\0*.mp4;*.mkv;*.mov;*.mp3;*.wav;*.txt;*.md;*.srt;*.vtt\0"));
        let title = wide(if english { "Choose a file" } else { "选择文件" });
        let mut dialog = OPENFILENAMEW { lStructSize: std::mem::size_of::<OPENFILENAMEW>() as u32,
            hwndOwner: owner as HWND, lpstrFilter: filter.as_ptr(), nFilterIndex: 1,
            lpstrFile: buffer.as_mut_ptr(), nMaxFile: buffer.len() as u32, lpstrTitle: title.as_ptr(),
            Flags: OFN_EXPLORER | OFN_NOCHANGEDIR | OFN_PATHMUSTEXIST | OFN_FILEMUSTEXIST,
            ..Default::default() };
        if unsafe { GetOpenFileNameW(&mut dialog) } == 0 { return dialog_cancel(); }
        selected_file(&dialog_path(&buffer)?, english)
    }
    pub fn reveal(path: &Path) -> Result<FileResult, String> {
        if !path.is_file() { return Err(format!("文件已不存在或不可访问：{}", path.display())); }
        let value = wide(path.to_str().ok_or("无法读取文件路径。")?);
        let mut item = null_mut();
        checked(unsafe { SHParseDisplayName(value.as_ptr(), null_mut(), &mut item, 0, null_mut()) }, "无法定位所选文件")?;
        let result = unsafe { SHOpenFolderAndSelectItems(item, 0, null(), 0) };
        unsafe { CoTaskMemFree(item.cast()); }
        checked(result, "无法打开文件所在目录")?;
        FileResult::at("revealed", path)
    }
    pub fn copy_path(owner: isize, path: &Path) -> Result<FileResult, String> {
        let value = wide(path.to_str().ok_or("无法读取文件路径。")?);
        unsafe {
            if OpenClipboard(owner as HWND) == 0 { return Err(format!("剪贴板正忙，路径未复制：{}", std::io::Error::last_os_error())); }
            struct Clipboard;
            impl Drop for Clipboard { fn drop(&mut self) { unsafe { CloseClipboard(); } } }
            let _clipboard = Clipboard;
            let memory = GlobalAlloc(GMEM_MOVEABLE, value.len() * 2);
            if memory.is_null() { return Err("无法分配剪贴板空间，路径未复制。".into()); }
            let destination = GlobalLock(memory);
            if destination.is_null() { GlobalFree(memory); return Err("无法写入剪贴板，路径未复制。".into()); }
            std::ptr::copy_nonoverlapping(value.as_ptr(), destination.cast::<u16>(), value.len());
            GlobalUnlock(memory);
            if EmptyClipboard() == 0 || SetClipboardData(13, memory).is_null() { // CF_UNICODETEXT
                GlobalFree(memory);
                return Err(format!("路径未复制：{}", std::io::Error::last_os_error()));
            }
            // SetClipboardData transfers the successful allocation to Windows.
        }
        FileResult::at("copied", path)
    }

    // IFileOperation's 23 slots and the sink's 19 slots follow shobjidl_core.h.
    // Only this module owns these narrowly declared COM interfaces.
    #[repr(C)]
    struct UnknownVtable {
        query: unsafe extern "system" fn(*mut c_void, *const GUID, *mut *mut c_void) -> HRESULT,
        add_ref: unsafe extern "system" fn(*mut c_void) -> u32,
        release: unsafe extern "system" fn(*mut c_void) -> u32,
    }
    #[repr(C)]
    struct OperationVtable {
        unknown: UnknownVtable, advise: usize, unadvise: usize,
        flags: unsafe extern "system" fn(*mut c_void, u32) -> HRESULT,
        message: usize, dialog: usize, properties: usize,
        owner: unsafe extern "system" fn(*mut c_void, HWND) -> HRESULT,
        apply_item: usize, apply_items: usize, rename: usize, renames: usize,
        move_item: usize, moves: usize, copy: usize, copies: usize,
        delete: unsafe extern "system" fn(*mut c_void, *mut c_void, *mut c_void) -> HRESULT,
        deletes: usize, new_item: usize,
        perform: unsafe extern "system" fn(*mut c_void) -> HRESULT,
        aborted: unsafe extern "system" fn(*mut c_void, *mut i32) -> HRESULT,
    }
    struct ComObject(*mut c_void);
    impl Drop for ComObject { fn drop(&mut self) { unsafe { if !self.0.is_null() { ((**(self.0 as *const *const UnknownVtable)).release)(self.0); } } } }
    const IID_OPERATION: GUID = GUID::from_u128(0x947aab5f_0a5c_4c13_b4d6_4bf7836fc9f8);
    const IID_ITEM: GUID = GUID::from_u128(0x43826d1e_e718_42ee_bc55_a1e261c37bfe);
    const IID_SINK: GUID = GUID::from_u128(0x04b0f1a7_9490_44bc_96e1_4296a31252e2);
    const IID_UNKNOWN: GUID = GUID::from_u128(0x00000000_0000_0000_c000_000000000046);
    fn same_guid(left: &GUID, right: &GUID) -> bool {
        left.data1 == right.data1 && left.data2 == right.data2 && left.data3 == right.data3 && left.data4 == right.data4
    }

    #[repr(C)]
    struct SinkVtable {
        unknown: UnknownVtable,
        start: unsafe extern "system" fn(*mut c_void) -> HRESULT,
        finish: unsafe extern "system" fn(*mut c_void, HRESULT) -> HRESULT,
        pre_rename: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *const u16) -> HRESULT,
        post_rename: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *const u16, HRESULT, *mut c_void) -> HRESULT,
        pre_move: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *mut c_void, *const u16) -> HRESULT,
        post_move: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *mut c_void, *const u16, HRESULT, *mut c_void) -> HRESULT,
        pre_copy: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *mut c_void, *const u16) -> HRESULT,
        post_copy: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *mut c_void, *const u16, HRESULT, *mut c_void) -> HRESULT,
        pre_delete: unsafe extern "system" fn(*mut c_void, u32, *mut c_void) -> HRESULT,
        post_delete: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, HRESULT, *mut c_void) -> HRESULT,
        pre_new: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *const u16) -> HRESULT,
        post_new: unsafe extern "system" fn(*mut c_void, u32, *mut c_void, *const u16, *const u16, u32, HRESULT, *mut c_void) -> HRESULT,
        progress: unsafe extern "system" fn(*mut c_void, u32, u32) -> HRESULT,
        reset: unsafe extern "system" fn(*mut c_void) -> HRESULT,
        pause: unsafe extern "system" fn(*mut c_void) -> HRESULT,
        resume: unsafe extern "system" fn(*mut c_void) -> HRESULT,
    }
    #[repr(C)]
    struct RecycleSink {
        vtable: &'static SinkVtable, references: AtomicU32,
        refused: AtomicBool, recycled: AtomicBool, result: AtomicI32,
    }
    impl RecycleSink {
        fn new() -> Self { Self { vtable: &SINK_VTABLE, references: AtomicU32::new(1), refused: AtomicBool::new(false), recycled: AtomicBool::new(false), result: AtomicI32::new(E_FAIL) } }
    }
    unsafe extern "system" fn query(this: *mut c_void, iid: *const GUID, out: *mut *mut c_void) -> HRESULT {
        if out.is_null() { return E_POINTER; }
        *out = null_mut();
        if iid.is_null() { return E_NOINTERFACE; }
        if same_guid(&*iid, &IID_UNKNOWN) || same_guid(&*iid, &IID_SINK) { *out = this; add_ref(this); S_OK } else { E_NOINTERFACE }
    }
    unsafe extern "system" fn add_ref(this: *mut c_void) -> u32 { (*(this as *mut RecycleSink)).references.fetch_add(1, Ordering::Relaxed) + 1 }
    unsafe extern "system" fn release(this: *mut c_void) -> u32 {
        let remaining = (*(this as *mut RecycleSink)).references.fetch_sub(1, Ordering::AcqRel) - 1;
        if remaining == 0 { drop(Box::from_raw(this as *mut RecycleSink)); }
        remaining
    }
    unsafe extern "system" fn noop(_: *mut c_void) -> HRESULT { S_OK }
    unsafe extern "system" fn finish(_: *mut c_void, _: HRESULT) -> HRESULT { S_OK }
    unsafe extern "system" fn pre_name(_: *mut c_void, _: u32, _: *mut c_void, _: *const u16) -> HRESULT { E_ABORT }
    unsafe extern "system" fn post_name(_: *mut c_void, _: u32, _: *mut c_void, _: *const u16, _: HRESULT, _: *mut c_void) -> HRESULT { S_OK }
    unsafe extern "system" fn pre_transfer(_: *mut c_void, _: u32, _: *mut c_void, _: *mut c_void, _: *const u16) -> HRESULT { E_ABORT }
    unsafe extern "system" fn post_transfer(_: *mut c_void, _: u32, _: *mut c_void, _: *mut c_void, _: *const u16, _: HRESULT, _: *mut c_void) -> HRESULT { S_OK }
    unsafe extern "system" fn pre_delete(this: *mut c_void, flags: u32, _: *mut c_void) -> HRESULT {
        // Refuse the operation BEFORE deletion if Shell proposes permanent removal.
        if flags & TSF_DELETE_RECYCLE_IF_POSSIBLE as u32 == 0 {
            (*(this as *mut RecycleSink)).refused.store(true, Ordering::Release);
            E_ABORT
        } else { S_OK }
    }
    unsafe extern "system" fn post_delete(this: *mut c_void, _: u32, _: *mut c_void, result: HRESULT, recycled: *mut c_void) -> HRESULT {
        let sink = &*(this as *mut RecycleSink);
        sink.result.store(result, Ordering::Release);
        // Microsoft documents a non-null new item as the item in the Recycle Bin.
        sink.recycled.store(result >= 0 && !recycled.is_null(), Ordering::Release);
        S_OK
    }
    unsafe extern "system" fn post_new(_: *mut c_void, _: u32, _: *mut c_void, _: *const u16, _: *const u16, _: u32, _: HRESULT, _: *mut c_void) -> HRESULT { S_OK }
    unsafe extern "system" fn progress(_: *mut c_void, _: u32, _: u32) -> HRESULT { S_OK }
    static SINK_VTABLE: SinkVtable = SinkVtable { unknown: UnknownVtable { query, add_ref, release }, start: noop, finish,
        pre_rename: pre_name, post_rename: post_name, pre_move: pre_transfer, post_move: post_transfer,
        pre_copy: pre_transfer, post_copy: post_transfer, pre_delete, post_delete,
        pre_new: pre_name, post_new, progress, reset: noop, pause: noop, resume: noop };

    fn file_metadata(path: &Path) -> Result<fs::Metadata, String> {
        let metadata = fs::symlink_metadata(path).map_err(|e| format!("原文件已不存在或不可访问（{}）：{e}", path.display()))?;
        if !metadata.is_file() || metadata.file_attributes() & 0x400 != 0 {
            return Err("仅允许将普通本地文件移至回收站，不操作目录或链接。".into());
        }
        Ok(metadata)
    }
    fn same_file(left: &fs::Metadata, right: &fs::Metadata) -> bool {
        left.file_size() == right.file_size() && left.last_write_time() == right.last_write_time() && left.creation_time() == right.creation_time()
    }
    pub fn trash(owner: isize, path: &Path) -> Result<FileResult, String> {
        let before = file_metadata(path)?;
        let text = wide(&format!("将以下原文件移至系统回收站？\n\n{}\n\n文件可从系统回收站恢复；若无法回收则停止。", path.display()));
        let title = wide("移至回收站");
        let answer = unsafe { MessageBoxW(owner as HWND, text.as_ptr(), title.as_ptr(), MB_OKCANCEL | MB_ICONWARNING | MB_DEFBUTTON2) };
        if answer == 0 { return Err(format!("无法显示原文件确认：{}", std::io::Error::last_os_error())); }
        if answer != IDOK { return FileResult::at("cancelled", path); }
        let after = file_metadata(path)?;
        if !same_file(&before, &after) { return Err("确认期间文件发生变化，已停止回收；请重新检查原路径。".into()); }
        recycle(owner, path)
    }
    fn recycle(owner: isize, path: &Path) -> Result<FileResult, String> {
        let value = wide(path.to_str().ok_or("无法读取原文件路径。")?);
        let mut item = ComObject(null_mut());
        checked(unsafe { SHCreateItemFromParsingName(value.as_ptr(), null_mut(), &IID_ITEM, &mut item.0) }, "无法读取待回收文件")?;
        let mut operation = ComObject(null_mut());
        checked(unsafe { CoCreateInstance(&FileOperation, null_mut(), CLSCTX_INPROC_SERVER, &IID_OPERATION, &mut operation.0) }, "系统回收站服务不可用")?;
        let sink = ComObject(Box::into_raw(Box::new(RecycleSink::new())).cast());
        let table = unsafe { &**(operation.0 as *const *const OperationVtable) };
        let flags = FOFX_RECYCLEONDELETE | FOFX_ADDUNDORECORD | FOFX_EARLYFAILURE | FOF_NOERRORUI |
            FOF_NOCONFIRMATION | FOF_SILENT | FOF_NO_CONNECTED_ELEMENTS | FOF_NORECURSEREPARSE;
        checked(unsafe { (table.flags)(operation.0, flags) }, "无法设置仅回收模式")?;
        checked(unsafe { (table.owner)(operation.0, owner as HWND) }, "无法关联回收确认窗口")?;
        checked(unsafe { (table.delete)(operation.0, item.0, sink.0) }, "无法排队回收所选文件")?;
        let performed = unsafe { (table.perform)(operation.0) };
        let mut aborted = 0;
        let aborted_result = unsafe { (table.aborted)(operation.0, &mut aborted) };
        let state = unsafe { &*(sink.0 as *const RecycleSink) };
        if state.refused.load(Ordering::Acquire) { return Err("此位置不支持系统回收，已阻止永久删除；原文件与记录保留。".into()); }
        checked(aborted_result, "无法确认系统回收结果；请检查原文件，记录保留")?;
        let item_result = state.result.load(Ordering::Acquire);
        let user_cancel = |value: HRESULT| matches!(value as u32, 0x800704C7 | 0x80270000); // ERROR_CANCELLED / COPYENGINE_E_USER_CANCELLED
        if user_cancel(performed) || user_cancel(item_result) { return FileResult::at("cancelled", path); }
        if item_result < 0 && item_result != E_FAIL { recycle_checked(item_result)?; }
        recycle_checked(performed)?;
        if aborted != 0 { return Err(format!("系统中止了回收操作（Windows 0x{:08X}），记录保留，请检查原文件。", item_result as u32)); }
        recycle_checked(item_result)?;
        if !state.recycled.load(Ordering::Acquire) { return Err("系统未提供回收站项目确认，记录保留，请检查原文件。".into()); }
        FileResult::at("trashed", path)
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        #[test]
        fn permanent_delete_is_refused_before_execution_and_success_needs_recycle_item() {
            let mut sink = RecycleSink::new();
            let this = (&mut sink as *mut RecycleSink).cast();
            unsafe {
                assert_eq!(pre_delete(this, 0, null_mut()), E_ABORT);
                assert!(sink.refused.load(Ordering::Acquire));
                assert_eq!(pre_delete(this, TSF_DELETE_RECYCLE_IF_POSSIBLE as u32, null_mut()), S_OK);
                post_delete(this, 0, null_mut(), S_OK, null_mut());
                assert!(!sink.recycled.load(Ordering::Acquire));
                post_delete(this, 0, null_mut(), E_ACCESSDENIED, this);
                assert!(!sink.recycled.load(Ordering::Acquire));
                post_delete(this, 0, null_mut(), S_OK, this);
                assert!(sink.recycled.load(Ordering::Acquire));
            }
        }
        #[test]
        #[ignore = "explicit synthetic-only Windows Recycle Bin smoke"]
        fn recycles_own_synthetic_file_with_shell_confirmation_evidence() {
            let _apartment = Apartment::new().unwrap();
            let path = std::env::temp_dir().join(format!("soundquill-synthetic-recycle-{}-{}.txt", std::process::id(), TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed)));
            let mut file = fs::OpenOptions::new().write(true).create_new(true).open(&path).unwrap();
            file.write_all(b"Synthetic SoundQuill recycle acceptance file only.").unwrap();
            drop(file);
            let result = recycle(0, &path).unwrap();
            assert_eq!(result.status, "trashed");
            assert!(!path.exists());
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn drop_consumes_only_the_recorded_file_once() {
        let dropped = DroppedFile::default();
        let path = PathBuf::from("selected.mp4");
        assert!(!dropped.take(&path));
        dropped.record(Some(path.clone()));
        assert!(!dropped.take(Path::new("another.txt")));
        assert!(dropped.take(&path));
        assert!(!dropped.take(&path));
    }
    #[test]
    fn native_selection_passes_media_by_path_and_keeps_text_import() {
        let root = std::env::temp_dir().join(format!("soundquill-synthetic-drop-{}-{}", std::process::id(), TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed)));
        fs::create_dir(&root).unwrap();
        let media = root.join("sample.MP4");
        let text = root.join("sample.vtt");
        fs::write(&media, b"media fixture").unwrap();
        fs::write(&text, b"WEBVTT").unwrap();
        let selected = selected_file(&media, true).unwrap();
        assert_eq!(selected.path.as_deref(), media.to_str());
        assert_eq!(selected.byte_length, Some(13));
        assert!(selected.text_bytes.is_none());
        let selected = selected_file(&text, true).unwrap();
        assert!(selected.path.is_none());
        assert_eq!(selected.text_bytes.as_deref(), Some(b"WEBVTT".as_slice()));
        fs::remove_file(media).unwrap();
        fs::remove_file(text).unwrap();
        fs::remove_dir(root).unwrap();
    }
    #[test]
    fn filenames_are_windows_safe_and_keep_reading_and_approximate_labels() {
        assert_eq!(export_filename("C:\\private\\公开示例-按句字幕-近似时间.srt", "srt").unwrap(), "公开示例-按句字幕-近似时间.srt");
        assert_eq!(export_filename("CON.srt", "srt").unwrap(), "_CON.srt");
        assert_eq!(export_filename(" bad:<name>? .vtt", "vtt").unwrap(), "bad__name__.vtt");
        assert!(export_filename("export.exe", "exe").is_err());
    }
    #[test]
    fn complete_bytes_replace_target_and_failed_commit_preserves_existing_destination() {
        let root = std::env::temp_dir().join(format!("soundquill-synthetic-save-{}-{}", std::process::id(), TEMP_SEQUENCE.fetch_add(1, Ordering::Relaxed)));
        fs::create_dir(&root).unwrap();
        let path = root.join("公开字幕.srt");
        fs::write(&path, b"old").unwrap();
        let bytes = "1\n00:00:00,123 --> 00:00:01,456\n公开示例。\n".as_bytes();
        write_export(&path, bytes).unwrap();
        assert_eq!(fs::read(&path).unwrap(), bytes);
        let directory = root.join("existing.srt");
        fs::create_dir(&directory).unwrap();
        fs::write(directory.join("keep.txt"), b"keep").unwrap();
        assert!(write_export(&directory, b"cannot replace directory").is_err());
        assert_eq!(fs::read(directory.join("keep.txt")).unwrap(), b"keep");
        assert!(!fs::read_dir(&root).unwrap().any(|v| v.unwrap().file_name().to_string_lossy().ends_with(".tmp")));
        fs::remove_file(directory.join("keep.txt")).unwrap();
        fs::remove_dir(directory).unwrap();
        fs::remove_file(path).unwrap();
        fs::remove_dir(root).unwrap();
    }
}
