//! Shared Tauri v2 desktop host lifecycle, CLI dispatch, single-instance lock, and console control.

use std::env;
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::net::TcpListener;
use std::path::PathBuf;

/// Parsed CLI options common to DontKwo desktop hosts.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct HostCliOptions {
    pub show_help: bool,
    pub show_version: bool,
    pub self_test: bool,
    pub headless: bool,
    pub port: Option<u16>,
    pub screenshot: Option<PathBuf>,
}

/// Errors returned while initializing desktop host services.
#[derive(Debug)]
pub enum HostError {
    InvalidArgument(String),
    AlreadyRunning(String),
    Io(io::Error),
}

impl fmt::Display for HostError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidArgument(msg) => write!(f, "Invalid host option: {msg}"),
            Self::AlreadyRunning(app) => write!(f, "Another instance of {app} is already running"),
            Self::Io(err) => write!(f, "Host I/O error: {err}"),
        }
    }
}

impl std::error::Error for HostError {}

impl From<io::Error> for HostError {
    fn from(err: io::Error) -> Self {
        Self::Io(err)
    }
}

/// Parse desktop host arguments consistently across all DontKwo Tauri apps.
pub fn parse_host_args<I, S>(args: I) -> Result<HostCliOptions, HostError>
where
    I: IntoIterator<Item = S>,
    S: AsRef<str>,
{
    let mut opts = HostCliOptions::default();
    let mut iter = args.into_iter().map(|s| s.as_ref().to_string());
    while let Some(arg) = iter.next() {
        match arg.as_str() {
            "-h" | "--help" => opts.show_help = true,
            "-V" | "--version" => opts.show_version = true,
            "--self-test" => opts.self_test = true,
            "--headless" => opts.headless = true,
            "--port" => {
                let raw = iter
                    .next()
                    .ok_or_else(|| HostError::InvalidArgument("--port requires a numeric port".into()))?;
                let parsed: u16 = raw
                    .parse()
                    .map_err(|_| HostError::InvalidArgument(format!("invalid port '{raw}'")))?;
                opts.port = Some(parsed);
            }
            "--screenshot" => {
                let raw = iter
                    .next()
                    .ok_or_else(|| HostError::InvalidArgument("--screenshot requires a file path".into()))?;
                opts.screenshot = Some(PathBuf::from(raw));
            }
            other if other.starts_with("--port=") => {
                let raw = &other["--port=".len()..];
                let parsed: u16 = raw
                    .parse()
                    .map_err(|_| HostError::InvalidArgument(format!("invalid port '{raw}'")))?;
                opts.port = Some(parsed);
            }
            other if other.starts_with("--screenshot=") => {
                let raw = &other["--screenshot=".len()..];
                if raw.is_empty() {
                    return Err(HostError::InvalidArgument("--screenshot path cannot be empty".into()));
                }
                opts.screenshot = Some(PathBuf::from(raw));
            }
            unknown => {
                return Err(HostError::InvalidArgument(format!("unknown flag '{unknown}'")));
            }
        }
    }
    Ok(opts)
}

/// Attach to parent terminal console on Windows only when CLI flags require terminal output.
pub fn attach_parent_console_if_needed(opts: &HostCliOptions) {
    let wants_console = opts.show_help
        || opts.show_version
        || opts.self_test
        || opts.headless
        || opts.screenshot.is_some();
    if !wants_console {
        return;
    }
    #[cfg(windows)]
    {
        use windows_sys::Win32::System::Console::{AttachConsole, ATTACH_PARENT_PROCESS};
        unsafe {
            AttachConsole(ATTACH_PARENT_PROCESS);
        }
    }
}

/// Bind an exclusive localhost TCP port without TOCTOU races.
pub fn bind_loopback_port(preferred: Option<u16>) -> Result<TcpListener, HostError> {
    let port = preferred.unwrap_or(0);
    TcpListener::bind(("127.0.0.1", port)).map_err(HostError::Io)
}

/// Kernel-backed single-instance lock releasing automatically on process exit.
pub struct InstanceGuard {
    _file: File,
}

fn instance_lock_dir() -> PathBuf {
    for key in ["LOCALAPPDATA", "XDG_RUNTIME_DIR", "HOME"] {
        if let Some(val) = env::var_os(key).filter(|v| !v.is_empty()) {
            return PathBuf::from(val);
        }
    }
    env::temp_dir()
}

/// Acquire a single-instance kernel lock for `app_id`.
pub fn acquire_single_instance(app_id: &str) -> Result<InstanceGuard, HostError> {
    let sanitized: String = app_id
        .chars()
        .map(|c| if c.is_ascii_alphanumeric() || c == '-' || c == '_' { c } else { '_' })
        .collect();
    let lock_path = instance_lock_dir().join(format!("{sanitized}.instance.lock"));
    if let Ok(meta) = fs::symlink_metadata(&lock_path) {
        if meta.file_type().is_symlink() {
            return Err(HostError::Io(io::Error::new(
                io::ErrorKind::InvalidInput,
                "single-instance lock path cannot be a symlink",
            )));
        }
    }
    let mut file = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(&lock_path)
        .map_err(HostError::Io)?;
    match file.try_lock() {
        Ok(()) => {
            let _ = file.set_len(0);
            let _ = writeln!(file, "{}", std::process::id());
            let _ = file.flush();
            Ok(InstanceGuard { _file: file })
        }
        Err(fs::TryLockError::WouldBlock) => Err(HostError::AlreadyRunning(sanitized)),
        Err(fs::TryLockError::Error(err)) => Err(HostError::Io(err)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_valid_flags_and_equals_form() {
        let opts = parse_host_args(["--self-test", "--headless", "--port=4123", "--screenshot", "out.png"])
            .expect("valid flags");
        assert!(opts.self_test);
        assert!(opts.headless);
        assert_eq!(opts.port, Some(4123));
        assert_eq!(opts.screenshot, Some(PathBuf::from("out.png")));
    }

    #[test]
    fn reject_invalid_or_incomplete_flags() {
        assert!(parse_host_args(["--port", "notanumber"]).is_err());
        assert!(parse_host_args(["--screenshot"]).is_err());
        assert!(parse_host_args(["--bogus"]).is_err());
    }

    #[test]
    fn loopback_port_binds_cleanly() {
        let listener = bind_loopback_port(Some(0)).expect("ephemeral loopback bind");
        let port = listener.local_addr().expect("addr").port();
        assert!(port > 0);
    }

    #[test]
    fn single_instance_blocks_second_acquire_until_dropped() {
        let unique = format!("adt_test_lock_{}", std::process::id());
        let stale_path = instance_lock_dir().join(format!("{unique}.instance.lock"));
        fs::write(&stale_path, b"999999\n").expect("seed stale lock file");
        let guard = acquire_single_instance(&unique).expect("stale lock file must not block acquire");
        assert!(acquire_single_instance(&unique).is_err());
        drop(guard);
        let reacquired = acquire_single_instance(&unique).expect("reacquire after drop succeeds");
        drop(reacquired);
        let _ = fs::remove_file(&stale_path);
    }
}
