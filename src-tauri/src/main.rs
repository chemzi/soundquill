#![cfg_attr(target_os = "windows", windows_subsystem = "windows")]
mod backend;
mod desktop_files;
use std::sync::Mutex;
use tauri::Manager;

#[tauri::command]
fn backend_status(state:tauri::State<'_,Mutex<backend::Backend>>)->backend::Status {
    match state.lock(){Ok(mut backend)=>backend.current_status(),Err(_)=>backend::Status::error("本地后端状态不可用，请重新打开应用。")}
}

#[tauri::command]
fn backend_retry(state:tauri::State<'_,Mutex<backend::Backend>>)->backend::Status {
    match state.lock(){Ok(mut backend)=>backend.retry_failed(backend::start_desktop_backend),Err(_)=>backend::Status::error("本地后端状态不可用，请稍后重新检测。")}
}

fn main() {
    backend::isolate_trial_profile();
    let app=tauri::Builder::default()
        .manage(desktop_files::DroppedFile::default())
        .on_window_event(|window,event|{
            if window.label()=="main" {
                if let tauri::WindowEvent::DragDrop(tauri::DragDropEvent::Drop{paths,..})=event {
                    window.state::<desktop_files::DroppedFile>().record(paths.first().cloned());
                }
            }
        })
        .setup(|app|{
            if let Some(window)=app.get_webview_window("main"){let _=window.set_title(&format!("听见 · {}", env!("CARGO_PKG_VERSION")));}
            let owned=backend::start_desktop_backend();
            app.manage(Mutex::new(owned));
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![backend_status,backend_retry,desktop_files::native_save_export,desktop_files::native_pick_media,desktop_files::native_open_dropped_file,desktop_files::native_reveal_file,desktop_files::native_copy_path,desktop_files::native_trash_file])
        .build(tauri::generate_context!())
        .expect("SoundQuill desktop window could not be initialized");
    app.run(|handle,event|{
        if matches!(event,tauri::RunEvent::ExitRequested{..}|tauri::RunEvent::Exit){
            if let Ok(mut owned)=handle.state::<Mutex<backend::Backend>>().lock(){owned.stop();}
        }
    });
}
