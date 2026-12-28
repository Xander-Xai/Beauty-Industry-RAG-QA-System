import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "frontend" / "Dockerfile"
APP_JSX = ROOT / "frontend" / "src" / "App.jsx"
INDEX_CSS = ROOT / "frontend" / "src" / "index.css"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _function_body(source: str, start_marker: str, end_marker: str) -> str:
    start = source.index(start_marker)
    end = source.index(end_marker, start)
    return source[start:end]


def _hex_to_rgb(hex_color: str):
    value = hex_color.lstrip("#")
    return tuple(int(value[i : i + 2], 16) / 255 for i in (0, 2, 4))


def _linearize(channel: float) -> float:
    return channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4


def _relative_luminance(hex_color: str) -> float:
    r, g, b = (_linearize(c) for c in _hex_to_rgb(hex_color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast_ratio(foreground: str, background: str) -> float:
    lighter = max(_relative_luminance(foreground), _relative_luminance(background))
    darker = min(_relative_luminance(foreground), _relative_luminance(background))
    return (lighter + 0.05) / (darker + 0.05)


def test_dockerfile_uses_npm_ci_with_lockfile():
    dockerfile = _read(DOCKERFILE)
    assert "COPY package.json package-lock.json ./" in dockerfile
    assert "RUN npm ci" in dockerfile
    assert "npm install" not in dockerfile


def test_handle_login_reads_json_once_and_falls_back_to_status():
    app = _read(APP_JSX)
    body = _function_body(app, "const handleLogin", "const handleLogout")
    assert body.count("response.json(") == 1
    assert "parseResponseError(response)" not in body
    assert re.search(r"parseError\(\s*data\s*\)", body)
    assert "HTTP ${response.status}" in body


def test_dynamic_path_segments_are_url_encoded():
    app = _read(APP_JSX)
    evidence = _function_body(app, "const openEvidence", "const sendMessage")
    assert "/api/media/${encodeURIComponent(docId)}" in evidence
    assert "/api/media/${docId}" not in evidence

    roles = _function_body(app, "const saveUserRoles", "const openEvidence")
    assert "/api/auth/users/${encodeURIComponent(user.user_id)}/roles" in roles
    assert "/api/auth/users/${user.user_id}/roles" not in roles


def test_send_message_surfaces_503_retry_after_and_logs_out_on_refresh_failure():
    app = _read(APP_JSX)
    body = _function_body(app, "const sendMessage", "const handleKeyDown")
    assert "response.status === 503" in body
    assert "retry_after" in body
    refresh_branch = body[body.index("response.status === 401") :]
    assert "refreshAccessToken()" in refresh_branch
    assert "handleLogout()" in refresh_branch


def test_inputs_have_accessible_names():
    app = _read(APP_JSX)

    login_panel = _function_body(app, 'className="login-panel"', "</form>")
    login_inputs = re.findall(r"<input\b.*?/>", login_panel, flags=re.S)
    assert len(login_inputs) == 2
    assert all("aria-label=" in tag for tag in login_inputs)

    admin_form = _function_body(app, 'className="admin-create-form"', '<div className="admin-matrix">')
    admin_inputs = re.findall(r"<input\b.*?/>", admin_form, flags=re.S)
    assert len(admin_inputs) == 4
    assert all("aria-label=" in tag for tag in admin_inputs)

    textarea = re.search(r"<textarea\b.*?/>", app, flags=re.S)
    assert textarea is not None
    assert "aria-label=" in textarea.group(0)


def test_chat_container_and_error_banners_have_aria_roles():
    app = _read(APP_JSX)
    chat_area = re.search(r'<main\b[^>]*className="chat-area"[^>]*>', app, flags=re.S)
    assert chat_area is not None
    assert 'role="log"' in chat_area.group(0)
    assert 'aria-live="polite"' in chat_area.group(0)

    assert 'className="login-error" role="alert"' in app
    assert 'className="admin-error" role="alert"' in app
    assert 'className="notice notice-error" role="alert"' in app
    assert "role={msg.role" in app and "'alert'" in app


def test_error_and_success_tokens_meet_wcag_aa_on_tinted_backgrounds():
    css = _read(INDEX_CSS)
    error_match = re.search(r"--error:\s*(#[0-9a-fA-F]{6})", css)
    success_match = re.search(r"--success:\s*(#[0-9a-fA-F]{6})", css)
    assert error_match, "--error token missing"
    assert success_match, "--success token missing"
    assert "#fef2f2" in css
    assert "#ecfdf5" in css

    assert _contrast_ratio(error_match.group(1), "#fef2f2") >= 4.5
    assert _contrast_ratio(success_match.group(1), "#ecfdf5") >= 4.5
