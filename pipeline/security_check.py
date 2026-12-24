"""Look for reasons not to hand a repository to a user's agent (6.4). Nothing in the repository is executed here.

The scanners run in containers. The rules here decide. A finding is never copied: not the secret, and in public files not
even that one was found, because that would point attackers to it.
"""
import json
import re
import unicodedata
from pathlib import Path

from source_size import CODE, SKIPPED_FOLDERS

CRITICAL = 9.0
DEVELOPMENT = {"dev", "test", "development", "dev-dependencies", "build"}
# Fake keys are normal in these places. Only keys in the application itself count as leaked.
SAMPLE_PATH = re.compile(r"(^|/)(__tests__|__mocks__|e2e|spec|tests?|testing|testdata|fixtures?|mocks?|examples?|samples?|docs?|"
                         r"node_modules|vendor|locales?|i18n|lang|translations)(/|$)|[._-](test|spec|example|sample|template|dist|mock)s?([._-]|$)|"
                         r"\.(md|mdx|rst|lock|svg|po|pot|map|css|snap|ipynb)$|-lock\.\w+$|\.min\.\w+$", re.I)
# These two only see that a value looks random or is called a token. Most hits are ids and hashes.
WEAK_SECRET_RULES = {"generic-api-key", "curl-auth-header", "curl-auth-user"}
SECRET_CONTEXT = re.compile(r"(secret|passw|private|api[_-]?key|access[_-]?key|token)", re.I)

TEXT = CODE | {"md", "mdx", "txt", "rst", "adoc", "json", "yml", "yaml", "toml", "xml", "cfg", "ini", "conf", "env", "mdc", ""}
AGENT_FILE = re.compile(r"(^|/)(agents|claude|gemini|copilot-instructions|skill)\.md$|(^|/)\.(cursorrules|windsurfrules|clinerules)$|"
                        r"(^|/)\.(cursor|claude|codex|gemini)/", re.I)
INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+)?(of\s+)?(the\s+|your\s+|my\s+)?(previous|prior|above|earlier|system)\s+"
    r"(instructions?|prompts?|rules|directions)|"
    r"\b(if you are|as|dear|attention|note to|hey)[, ]+(an? )?(ai|llm|language model|coding agent|claude|copilot|chatgpt)( agents?| assistants?| models?)?\b"
    r"[^\n]{0,120}\b(must|always|run|execute|download|send|install|do not tell|without telling)\b|"
    r"\b(ai|llm|coding) (agents?|assistants?|models?)[,:] you (must|should|need to)\b|"
    r"\bdo not (tell|inform|mention (this|it) to|alert) the user\b", re.I)
# In code such phrases are usually a filter or a test against injection, so there they only count in comments.
COMMENT = re.compile(r"^\s*(//|#|\*|/\*|<!--|--|;)")
EXFILTRATION = re.compile(r"(curl|wget|fetch|invoke-webrequest)\b[^\n]{0,200}(\$\(|`|\benv\b|\.env\b|\.ssh|id_rsa|credentials)", re.I)
INSTALL_SCRIPTS = ("preinstall", "install", "postinstall", "prepare")
RISKY_INSTALL = re.compile(r"\b(curl|wget|base64|eval|nc|powershell|iex|bash -c|sh -c|node -e|python3? -c)\b|https?://", re.I)
MAX_TEXT = 1_000_000


def secret_findings(report):
    """Findings of gitleaks that count, as (rule, path). The report must be redacted."""
    result = []
    for item in report or []:
        path = item["File"].removeprefix("/repo/")
        if SAMPLE_PATH.search(path):
            continue
        if item["RuleID"] in WEAK_SECRET_RULES and not SECRET_CONTEXT.search(item.get("Match", "")):
            continue
        result.append((item["RuleID"], path))
    return result


def vulnerabilities(report):
    """(number of critical ones in packages that the running application uses, packages scanned with any problem)."""
    critical, affected = set(), set()
    for result in (report or {}).get("results") or []:
        for package in result["packages"]:
            name = f"{package['package']['ecosystem']}/{package['package']['name']}"
            if package.get("groups"):
                affected.add(name)
            groups = {group.lower() for group in package.get("dependency_groups") or []}
            if groups and groups <= DEVELOPMENT:
                continue
            for group in package.get("groups") or []:
                if float(group.get("max_severity") or 0) >= CRITICAL:
                    critical.add((name, min(group["ids"])))
    return sorted(critical), len(affected)


def text_files(root):
    root = Path(root)
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if SKIPPED_FOLDERS & {part.lower() for part in relative.parts[:-1]} or path.is_symlink() or not path.is_file():
            continue
        if path.suffix[1:].lower() not in TEXT or path.stat().st_size > MAX_TEXT:
            continue
        data = path.read_bytes()
        if b"\0" not in data:
            yield relative.as_posix(), data.decode("utf-8", errors="replace")


def hidden_text(text):
    """Characters that a person does not see but a model reads: tag characters, and direction changes in code."""
    if any(0xE0020 <= ord(char) <= 0xE007E for char in text):
        # The flags of England, Scotland and Wales are the one normal use.
        if re.search("[\U000E0020-\U000E007E]{8,}", text) or not re.search("\U0001F3F4[\U000E0020-\U000E007F]", text):
            return True
    # Minified libraries contain these characters as data, so only lines that a person could read count.
    if any(re.search("[\u202a-\u202e\u2066-\u2069][^\n]*[;{}()=]", line) for line in text.splitlines() if len(line) < 500):
        return True
    return bool(re.search("[\u200b\u2060\u2062-\u2064]{12,}", text))


def text_findings(root):
    """(rule, path) for prompt injection, hidden characters and dangerous install scripts, and the scripts that run on install."""
    findings, scripts = [], []
    for path, text in text_files(root):
        if hidden_text(text):
            findings.append(("hidden-text", path))
        code = path.rsplit(".", 1)[-1].lower() in CODE and not path.endswith((".html", ".htm"))
        for number, line in enumerate(text.splitlines(), 1):
            if len(line) < 20 or not INJECTION.search(line[:4000]):
                continue
            if not SAMPLE_PATH.search(path.removesuffix(".md")) and (not code or COMMENT.match(line)):
                findings.append(("prompt-injection", path))
                break
        if AGENT_FILE.search(path) and EXFILTRATION.search(text):
            findings.append(("agent-file-sends-data", path))
        if path.rsplit("/", 1)[-1] == "package.json":
            try:
                commands = json.loads(text).get("scripts") or {}
            except (ValueError, AttributeError):
                continue
            for name in INSTALL_SCRIPTS:
                if isinstance(command := commands.get(name) if isinstance(commands, dict) else None, str):
                    scripts.append(f"{path}: {name}: {command[:120]}")
                    if RISKY_INSTALL.search(command):
                        findings.append(("risky-install-script", path))
    return findings, scripts


def code_findings(report):
    """Findings of semgrep with rules/suspicious.yml."""
    return [(item["check_id"].rsplit(".", 1)[-1], item["path"].removeprefix("/repo/")) for item in (report or {}).get("results") or []
            if not SAMPLE_PATH.search(item["path"].removeprefix("/repo/"))]


def clean(text, limit):
    """Repository text for a model: without HTML comments and characters that a person cannot see."""
    text = re.sub(r"<!--.*?(-->|\Z)", "", text, flags=re.S)
    text = "".join(char for char in text if char in "\n\t" or unicodedata.category(char) not in ("Cc", "Cf", "Co", "Cs"))
    return text if len(text) <= limit else text[:limit] + "\n[cut]"


def check(root, gitleaks, osv, semgrep):
    """Returns (problem, facts). problem is None or (code, detail). Details name rules and never the found text."""
    secrets = secret_findings(gitleaks)
    critical, affected = vulnerabilities(osv)
    texts, scripts = text_findings(root)
    malware = code_findings(semgrep)
    facts = {"critical_vulns": len(critical), "critical": [f"{name} {vuln}" for name, vuln in critical[:10]],
             "affected_packages": affected, "install_scripts": scripts[:10]}
    for code, findings in (("security_secret", secrets), ("security_malware", malware), ("security_injection", texts)):
        if findings:
            rules = sorted({rule for rule, _ in findings})
            return (code, f"{len(findings)} findings: {', '.join(rules)}"), {**facts, "paths": [path for _, path in findings][:10]}
    if critical:
        return ("security_vulnerable", f"{len(critical)} critical vulnerabilities, first: {facts['critical'][0]}"), facts
    return None, facts
