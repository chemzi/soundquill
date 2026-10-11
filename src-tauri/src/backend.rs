use serde::{Deserialize, Serialize};
use std::{io::{BufRead, BufReader, Write}, path::{Path,PathBuf}, process::{Child,Command,Stdio},
          sync::mpsc, thread, time::{Duration,Instant}};

#[derive(Clone,Serialize,Deserialize)]
pub struct Status {
    pub ready: bool,
    pub url: Option<String>,
    pub instance: Option<String>,
    pub error: Option<String>,
}
impl Status {
    pub fn error(message: impl Into<String>) -> Self {
        Self {ready:false,url:None,instance:None,error:Some(message.into())}
    }
}

#[cfg(windows)]
struct OwnedJob(windows_sys::Win32::Foundation::HANDLE);
#[cfg(windows)]
unsafe impl Send for OwnedJob {}
#[cfg(windows)]
impl OwnedJob {
    fn assign(child:&Child)->Result<Self,String>{
        use std::os::windows::io::AsRawHandle;
        use windows_sys::Win32::{Foundation::CloseHandle,System::JobObjects::*};
        unsafe {
            let handle=CreateJobObjectW(std::ptr::null(),std::ptr::null());
            if handle.is_null(){return Err("无法建立后端进程回收边界。".into());}
            let mut info:JOBOBJECT_EXTENDED_LIMIT_INFORMATION=std::mem::zeroed();
            info.BasicLimitInformation.LimitFlags=JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            if SetInformationJobObject(handle,JobObjectExtendedLimitInformation,&info as *const _ as _,std::mem::size_of_val(&info) as u32)==0
                || AssignProcessToJobObject(handle,child.as_raw_handle())==0 {
                CloseHandle(handle);
                return Err("无法登记后端进程归属，已停止启动。".into());
            }
            Ok(Self(handle))
        }
    }
}
#[cfg(windows)]
impl Drop for OwnedJob {
    fn drop(&mut self){unsafe{windows_sys::Win32::Foundation::CloseHandle(self.0);}}
}

pub struct Backend {
    child:Option<Child>,
    pub status:Status,
    #[cfg(windows)]
    job:Option<OwnedJob>,
}
impl Backend {
    pub fn failed(message:impl Into<String>)->Self{
        Self{child:None,status:Status::error(message),#[cfg(windows)] job:None}
    }
    pub fn launch(mut command:Command,timeout:Duration)->Self{
        command.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null());
        #[cfg(windows)] {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000); // CREATE_NO_WINDOW: only the Python helper.
        }
        let child=match command.spawn(){Ok(child)=>child,Err(_)=>return Self::failed("无法启动已有API Python，请检查本地配置。")};
        let mut backend=Self{child:Some(child),status:Status::error("本地后端尚未就绪。"),#[cfg(windows)] job:None};
        #[cfg(windows)] {
            match OwnedJob::assign(backend.child.as_ref().unwrap()){
                Ok(job)=>backend.job=Some(job),
                Err(message)=>{backend.status=Status::error(message);backend.stop();return backend;}
            }
        }
        if backend.child.as_mut().unwrap().stdin.as_mut().unwrap().write_all(b"start\n").is_err(){
            backend.status=Status::error("本地后端控制通道不可用。");backend.stop();return backend;
        }
        let stdout=backend.child.as_mut().unwrap().stdout.take().unwrap();
        let (send,receive)=mpsc::channel();
        thread::spawn(move||{
            let reader=BufReader::new(stdout);
            for line in reader.lines().take(8){
                let Ok(line)=line else {break};
                if line.len()>8192 {break;}
                if send.send(line).is_err(){break;}
            }
        });
        let deadline=Instant::now()+timeout;
        while Instant::now()<deadline {
            match receive.recv_timeout(Duration::from_millis(50)){
                Ok(line)=>{
                    let Ok(event)=serde_json::from_str::<serde_json::Value>(&line) else {continue};
                    if event["event"]=="error" {
                        backend.status=Status::error(event["message"].as_str().unwrap_or("本地后端启动失败。"));
                        break;
                    }
                    if event["event"]=="ready" && event["protocol"]==1 {
                        let url=event["url"].as_str().unwrap_or("");
                        let instance=event["instance"].as_str().unwrap_or("");
                        // Production uses the fixed, narrowly CSP-allowed port.
                        if url!="http://127.0.0.1:8765" || instance.len()!=32 || !instance.bytes().all(|b|b.is_ascii_hexdigit()){
                            backend.status=Status::error("本地后端就绪信息无效，已拒绝连接。");
                            break;
                        }
                        backend.status=Status{ready:true,url:Some(url.into()),instance:Some(instance.into()),error:None};
                        return backend;
                    }
                },
                Err(mpsc::RecvTimeoutError::Disconnected)=>{backend.status=Status::error("本地后端未提供有效就绪信息。");break},
                Err(mpsc::RecvTimeoutError::Timeout)=>{},
            }
        }
        if backend.status.error.as_deref()==Some("本地后端尚未就绪。"){
            backend.status=Status::error("本地后端启动超时，已回收本次进程。");
        }
        backend.stop();
        backend
    }
    pub fn current_status(&mut self)->Status{
        if let Some(child)=self.child.as_mut(){
            if !matches!(child.try_wait(),Ok(None)){
                self.status=Status::error("本地后端已退出，请关闭并重新打开听见。");
                self.stop(); // Drop the owned Job immediately; a dead parent may leave descendants.
            }
        }
        self.status.clone()
    }
    pub fn stop(&mut self){
        if let Some(mut child)=self.child.take(){
            if let Some(mut stdin)=child.stdin.take(){let _=stdin.write_all(b"shutdown\n");}
            let deadline=Instant::now()+Duration::from_secs(20);
            while Instant::now()<deadline && matches!(child.try_wait(),Ok(None)){thread::sleep(Duration::from_millis(30));}
            if matches!(child.try_wait(),Ok(None)){let _=child.kill();}
            let _=child.wait();
        }
        #[cfg(windows)] {self.job.take();} // Kills remaining owned descendants, also on parent crash.
        if self.status.ready {self.status=Status::error("本地后端已停止。");}
    }
}
impl Drop for Backend {fn drop(&mut self){self.stop();}}

pub fn project_root()->Result<PathBuf,String>{
    if let Some(root)=std::env::var_os("SOUNDQUILL_PROJECT_ROOT"){
        let root=PathBuf::from(root);
        if root.join("backend/desktop.py").is_file(){return Ok(root);}
        return Err("指定的开发项目目录无效。".into());
    }
    if let Ok(exe)=std::env::current_exe(){
        for root in exe.ancestors().skip(1).take(6){
            if root.join("backend/desktop.py").is_file() && root.join(".local-runtime.json").is_file(){return Ok(root.into());}
        }
    }
    Err("未找到开发包的项目与本地配置，请从项目版本目录启动。".into())
}

pub fn start_project(root:&Path)->Backend{
    let config=match std::fs::read(root.join(".local-runtime.json")).ok().and_then(|bytes|{
        serde_json::from_slice::<serde_json::Value>(bytes.strip_prefix(&[239,187,191]).unwrap_or(&bytes)).ok()
    }){
        Some(config)=>config,None=>return Backend::failed("缺少或无法读取本地运行配置，请先配置API Python和既有模型路径。")
    };
    let python=match config["api_python"].as_str(){
        Some(path) if Path::new(path).is_file()=>path,
        _=>return Backend::failed("本地API Python路径不可用，请检查配置。")
    };
    let paths=match std::env::join_paths([root.join(".runtime/site-packages"),root.into()]){
        Ok(paths)=>paths,Err(_)=>return Backend::failed("项目依赖路径无效。")
    };
    let mut command=Command::new(python);
    command.args(["-B","-m","backend.desktop"]).current_dir(root)
        .env("PYTHONPATH",paths).env("PYTHONDONTWRITEBYTECODE","1");
    Backend::launch(command,Duration::from_secs(15))
}

pub fn start_desktop_backend()->Backend{
    if let Ok(exe)=std::env::current_exe(){
        if let Some(folder)=exe.parent(){
            let sidecar=folder.join("soundquill-backend.exe");
            if sidecar.is_file(){
                let mut command=Command::new(sidecar);
                command.current_dir(folder);
                return Backend::launch(command,Duration::from_secs(15));
            }
        }
    }
    match project_root(){Ok(root)=>start_project(&root),Err(error)=>Backend::failed(error)}
}

#[cfg(test)]
mod tests {
    use super::*;
    fn python()->String{std::env::var("SOUNDQUILL_TEST_PYTHON").expect("Set the existing API Python path for lifecycle tests")}
    fn command(code:&str)->Command {
        let mut command=Command::new(python());
        command.args(["-B","-c",code]);
        command
    }
    #[test]
    fn startup_failure_timeout_and_owned_shutdown(){
        let mut early=Backend::launch(command("import sys;sys.stdin.readline();sys.exit(3)"),Duration::from_secs(3));
        assert!(!early.status.ready && early.child.is_none());
        early.stop();
        let waiting=Backend::launch(command("import sys,time;sys.stdin.readline();time.sleep(60)"),Duration::from_millis(200));
        assert!(!waiting.status.ready && waiting.child.is_none());
        let ready=r#"import sys,json
sys.stdin.readline()
print(json.dumps({'event':'ready','protocol':1,'url':'http://127.0.0.1:8765','instance':'a'*32}),flush=True)
sys.stdin.readline()
"#;
        for _ in 0..2 {
            let mut owned=Backend::launch(command(ready),Duration::from_secs(3));
            assert!(owned.current_status().ready);
            owned.stop();
            assert!(owned.child.is_none());
        }
    }
    #[cfg(windows)]
    #[test]
    fn owned_descendant_exits_and_unrelated_process_survives(){
        use std::os::windows::process::CommandExt;
        use windows_sys::Win32::{Foundation::{CloseHandle,WAIT_TIMEOUT},System::Threading::*};
        let mut unrelated=command("import time;time.sleep(60)").creation_flags(0x08000000).spawn().unwrap();
        let file=std::env::temp_dir().join(format!("soundquill-tree-{}.txt",std::process::id()));
        let code=r#"import sys,json,subprocess,os
sys.stdin.readline()
child=subprocess.Popen([sys.executable,'-B','-c','import time;time.sleep(60)'],creationflags=0x08000000)
open(os.environ['SOUNDQUILL_TREE_FILE'],'w').write(str(child.pid))
print(json.dumps({'event':'ready','protocol':1,'url':'http://127.0.0.1:8765','instance':'b'*32}),flush=True)
sys.stdin.readline()
"#;
        let mut cmd=command(code);
        cmd.env("SOUNDQUILL_TREE_FILE",&file);
        let mut owned=Backend::launch(cmd,Duration::from_secs(5));
        assert!(owned.status.ready);
        let pid:u32=std::fs::read_to_string(&file).unwrap().parse().unwrap();
        let process=unsafe{OpenProcess(PROCESS_SYNCHRONIZE,false as i32,pid)};
        assert!(!process.is_null());
        owned.stop();
        assert_ne!(unsafe{WaitForSingleObject(process,3000)},WAIT_TIMEOUT);
        unsafe{CloseHandle(process);}
        assert!(unrelated.try_wait().unwrap().is_none());
        unrelated.kill().unwrap();unrelated.wait().unwrap();
        std::fs::remove_file(file).unwrap();
    }
    #[test]
    fn actual_project_backend_normal_conflict_and_restart(){
        let root=Path::new(env!("CARGO_MANIFEST_DIR")).parent().unwrap();
        assert!(root.join(".local-runtime.json").is_file(),"This machine-specific integration test requires the existing local config.");
        let mut first=start_project(root);
        assert!(first.current_status().ready,"{}",first.status.error.as_deref().unwrap_or(""));
        let conflict=start_project(root);
        assert!(!conflict.status.ready && conflict.status.error.as_deref().unwrap_or("").contains("占用"));
        assert!(first.current_status().ready);
        first.stop();
        assert!(!first.current_status().ready);
        let mut second=start_project(root);
        assert!(second.current_status().ready);
        second.stop();
    }
    #[cfg(windows)]
    #[test]
    fn ready_parent_crash_immediately_reaps_owned_descendant(){
        use windows_sys::Win32::{Foundation::{CloseHandle,WAIT_TIMEOUT},System::Threading::*};
        let file=std::env::temp_dir().join(format!("soundquill-crash-{}.txt",std::process::id()));
        let code=r#"import sys,json,subprocess,os,time
sys.stdin.readline()
child=subprocess.Popen([sys.executable,'-B','-c','import time;time.sleep(60)'],creationflags=0x08000000)
open(os.environ['SOUNDQUILL_TREE_FILE'],'w').write(str(child.pid))
print(json.dumps({'event':'ready','protocol':1,'url':'http://127.0.0.1:8765','instance':'c'*32}),flush=True)
time.sleep(.2)
os._exit(7)
"#;
        let mut cmd=command(code);cmd.env("SOUNDQUILL_TREE_FILE",&file);
        let mut owned=Backend::launch(cmd,Duration::from_secs(5));
        assert!(owned.status.ready);
        let pid:u32=std::fs::read_to_string(&file).unwrap().parse().unwrap();
        let process=unsafe{OpenProcess(PROCESS_SYNCHRONIZE,0,pid)};
        assert!(!process.is_null());
        let until=Instant::now()+Duration::from_secs(3);
        while owned.current_status().ready && Instant::now()<until {thread::sleep(Duration::from_millis(30));}
        assert!(!owned.status.ready && owned.child.is_none() && owned.job.is_none());
        assert_ne!(unsafe{WaitForSingleObject(process,3000)},WAIT_TIMEOUT);
        unsafe{CloseHandle(process);}
        std::fs::remove_file(file).unwrap();
    }
}
