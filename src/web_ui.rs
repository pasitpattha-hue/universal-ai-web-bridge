#![forbid(unsafe_code)]

/// Embedded zero-dependency Web Chat & Dashboard UI served at `GET /`.
pub const DASHBOARD_HTML: &str = include_str!("../web/index.html");
