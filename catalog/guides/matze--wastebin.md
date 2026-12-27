commit: c0ec9687ba41e8806654f34841e9a739f0264ced

**How it works.** Cargo workspace: `wastebin_core` (storage), `wastebin_highlight` (syntax, Markdown), `wastebin_server` (axum 0.8, askama templates), `wastebin_ctl` (CLI: list, delete, purge). In the paths below, S = `crates/wastebin_server`. Templates, CSS, JS, SQL and favicon are compiled in, so every change needs a rebuild. Pages work without JavaScript.

**Routes** (all in `crates/wastebin_server/src/main.rs:make_app`)
- `GET /` new-paste page; `POST /new` form insert, redirects to `/{id}.{ext}` or `/burn/{id}`; `POST /` JSON insert `{text, extension, title, expires (seconds), burn_after_reading, password, owner}`, returns `{path, owner}`
- `GET|POST /{id}[.ext]` highlighted view (POST carries `password`, `confirm_burn=1`); `DELETE /{id}` JSON; `POST /delete/{id}` form
- `/raw/{id}`, `/dl/{id}`, `/qr/{id}`, `/md/{id}` rendered Markdown, `/burn/{id}` link page, `/theme?pref=dark|light|system`
- There is no list, search, edit, view counter or account.

**Data.** SQLite, tables `entries(id, uid, data, burn_after_reading, nonce, expires, title)` and `uids`. `data` is zstd-compressed, then encrypted if there is a password, so SQL cannot search text. `extension` is not stored, it only lives in the URL.

**Ownership.** No login. A signed `uid` cookie (list of i64, first is the primary one) marks the browser that created a paste. Extract it in a handler with `uids: Option<Uids>`; `can_delete` in the paste handler shows the check. The cookie is `Secure` in `crates/wastebin_server/src/handlers/mod.rs:uid_cookie`: over plain HTTP on a host other than localhost, and in curl, it is not sent back, so delete fails. Remove `set_secure` if it must work there.

**Recipes**
- *New stored field:* (1) add `crates/wastebin_core/src/migrations/0008-….sql` (`ALTER TABLE entries ADD COLUMN …`) and an `M::up(include_str!(…))` at the end of the list in `crates/wastebin_core/src/db.rs:Handler`; (2) same file: the field in `write::Entry`, both `INSERT` statements in `insert`, and `read::Metadata` with the `SELECT` in `get_metadata` (or `read::ListEntry` with `list`); (3) the `Entry` struct and its `From` in both `crates/wastebin_server/src/handlers/insert/form.rs` and `crates/wastebin_server/src/handlers/insert/api.rs`; (4) an input in `crates/wastebin_server/templates/index.html`; (5) to show it, a field in the `Paste` struct of `crates/wastebin_server/src/handlers/html/paste.rs` and in `crates/wastebin_server/templates/paste.html`. That template is also extended by `formatted.html`, `qr.html` and `rendered.html`, so `Qr` in `crates/wastebin_server/src/handlers/html/qr.rs` and the struct in `crates/wastebin_server/src/handlers/html/rendered.rs` need every field that `paste.html` uses.
- *New query:* a variant in `enum Command`, an arm in `Handler::run`, a method on `Handler` with the SQL, and an async method on `Database` that sends the command and awaits a oneshot. Copy `DeleteFor` / `delete_for` or `List` / `list`. Filter expired rows yourself: `expires IS NULL OR expires >= datetime('now')`. They stay in the table until opened or purged.
- *New page:* a handler file next to `crates/wastebin_server/src/handlers/html/burn.rs` (smallest example), `pub mod` in `crates/wastebin_server/src/handlers/html/mod.rs`, a route in `make_app`. The struct derives `Template, WebTemplate`, has `#[template(path = "x.html")]` and needs `page: Page`, `theme: Option<Theme>`, `lang: Lang`, because `base.html` uses them. The template starts with `{% extends "base.html" %}` and fills `{% block content %}`; centered boxes use `<div class="flex-center"><div class="dialog">`. Return errors with `make_error(err, page, theme, lang)`. A fixed path such as `/list` wins over `/{id}`.
- *Header link:* on all pages but the first in `crates/wastebin_server/templates/base.html`. `index.html` replaces the whole `body` block and has its own header, so add it there too.
- *New JS or CSS file:* an `Asset` in `crates/wastebin_server/src/page.rs:Assets` and its entry in the `assets` array of `make_app`. For styles just append to `crates/wastebin_server/src/style.css`; use its variables such as `var(--selection-bg)`.
- *Texts:* `crates/wastebin_server/src/i18n.rs`, used as `{{ lang.t("key") }}`. Add to `EN`; missing German and Chinese keys fall back to it.
- *New setting:* name in `crates/wastebin_core/src/env.rs:vars`, reader in `crates/wastebin_server/src/env.rs`, call in `main.rs:start`; pages get it through `crates/wastebin_server/src/page.rs:Page`, whose `new` is also called in `crates/wastebin_server/src/test_helpers.rs`.
- *Cleanup job:* in `start` (main.rs), `tokio::spawn` a loop that calls `db.purge()`. Enable tokio's `time` feature in the server's `Cargo.toml`.

**Settings** (environment): `WASTEBIN_DATABASE_PATH` (default is memory only, so set it), `WASTEBIN_ADDRESS_PORT` (`0.0.0.0:8088`), `WASTEBIN_TITLE`, `WASTEBIN_PASTE_EXPIRATIONS` (`0=d,10m,1h,1d,1w,1M,1y`, `=d` is the default, 0 never), `WASTEBIN_MAX_BODY_SIZE`, `WASTEBIN_BASE_URL` (for QR codes), `WASTEBIN_SIGNING_KEY` (64+ bytes; without it cookies stop working after a restart), `WASTEBIN_PASSWORD_SALT`. Title, expiry choices and size limit need no code change.

**Traps**
- The CSP allows no inline script and no `style="…"` or `onclick`: put them in the JS and CSS files.
- `crates/wastebin_server/src/javascript/index.js` runs without null checks for `stats`, `langs`, `filter`, `open`, `drop-overlay` and `burn-after-reading`: if you remove one of these elements, remove its code too.
- Highlighted HTML is cached by id and extension. If pastes become editable, the cache must be cleared for that id.
- `Database::get` deletes burn-after-reading pastes. Use `get_metadata` when you only need the title or expiry.
- Clippy denies `unwrap` and lossy casts, but `cargo build` does not.
- A release build uses fat LTO and is slow. Use `cargo build` while working and `cargo test -p wastebin` for server tests; `test_helpers.rs:Client` starts a real server with an in-memory database.
