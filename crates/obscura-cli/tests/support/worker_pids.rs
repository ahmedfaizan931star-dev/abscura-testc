use std::fs;

/// Read the parent PID from procfs. The per-thread children list depends on
/// CONFIG_PROC_CHILDREN, which is optional even on a Linux host with procfs.
pub fn workers(parent: u32) -> Vec<u32> {
    let mut children = Vec::new();
    for entry in fs::read_dir("/proc").expect("read procfs").flatten() {
        let Ok(pid) = entry.file_name().to_string_lossy().parse::<u32>() else { continue };
        // A process can exit between listing the directory and opening status.
        let Ok(status) = fs::read_to_string(entry.path().join("status")) else { continue };
        let ppid = status.lines()
            .find_map(|line| line.strip_prefix("PPid:"))
            .and_then(|value| value.trim().parse::<u32>().ok());
        if ppid == Some(parent) {
            children.push(pid);
        }
    }
    children.sort_unstable();
    children
}
