"""Isolated place where an untrusted application is installed and started (6.5).

One application gets one network without a way out and one disk image with a fixed size. All of its containers share one network
namespace, so a database is at localhost, as on a developer's machine.

- During installation a proxy next to the network forwards to the package sources in PACKAGE_HOSTS.
- Before the application starts, the proxy is removed. From then on nothing outside can be reached.
- The application runs without root, without capabilities and with limits for memory, processors, processes and time.
"""
import re
import secrets
import shlex
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

HERE = Path(__file__).resolve().parent
USER = "10001"
BASE_IMAGE = "python:3.12-slim-bookworm"
CHECK_IMAGE = "alreadybuilt-check"
PROXY_PORT = 3128
DISK = "14G"
MEMORY = "7g"

PACKAGE_HOSTS = """
registry.npmjs.org registry.yarnpkg.com repo.yarnpkg.com nodejs.org npm.jsr.io jsr.io deno.land bun.sh
pypi.org files.pythonhosted.org
proxy.golang.org sum.golang.org storage.googleapis.com go.dev dl.google.com
index.crates.io static.crates.io crates.io static.rust-lang.org
rubygems.org index.rubygems.org
repo.packagist.org packagist.org getcomposer.org
repo.maven.apache.org repo1.maven.org maven.google.com plugins.gradle.org plugins-artifacts.gradle.org services.gradle.org
downloads.gradle.org jcenter.bintray.com jitpack.io repo.spring.io repo.clojars.org oss.sonatype.org s01.oss.sonatype.org
central.sonatype.com maven.pkg.jetbrains.space packages.jetbrains.team repo.scala-sbt.org repo.typesafe.com
api.nuget.org www.nuget.org globalcdn.nuget.org
hex.pm repo.hex.pm builds.hex.pm
pub.dev
hackage.haskell.org opam.ocaml.org
binaries.prisma.sh fonts.googleapis.com fonts.gstatic.com
github.com codeload.github.com api.github.com raw.githubusercontent.com objects.githubusercontent.com
release-assets.githubusercontent.com
""".split()

# Servers that an application can ask for. Fixed images and test passwords, reachable at localhost.
SERVICES = {
    "postgresql": {"image": "postgres:17-alpine", "port": 5432,
                   "data": "/var/lib/postgresql/data", "env": {"POSTGRES_USER": "app", "POSTGRES_PASSWORD": "app", "POSTGRES_DB": "app"}},
    "mysql": {"image": "mysql:8.4", "port": 3306,
              "data": "/var/lib/mysql", "env": {"MYSQL_USER": "app", "MYSQL_PASSWORD": "app", "MYSQL_DATABASE": "app", "MYSQL_ROOT_PASSWORD": "app"}},
    "mariadb": {"image": "mariadb:11", "port": 3306,
                "data": "/var/lib/mysql", "env": {"MARIADB_USER": "app", "MARIADB_PASSWORD": "app", "MARIADB_DATABASE": "app", "MARIADB_ROOT_PASSWORD": "app"}},
    "mongodb": {"image": "mongo:7", "port": 27017, "data": "/data/db", "env": {}},
    "redis": {"image": "redis:7-alpine", "port": 6379, "data": "/data", "env": {}},
    "memcached": {"image": "memcached:1.6-alpine", "port": 11211, "env": {}},
    "rabbitmq": {"image": "rabbitmq:4-alpine", "port": 5672, "data": "/var/lib/rabbitmq", "env": {}},
    "smtp": {"image": "axllent/mailpit:latest", "port": 1025, "env": {}},
}

HOME = "/work/home"
ENVIRONMENT = {
    "HOME": HOME, "TMPDIR": "/work/tmp", "CI": "1", "LANG": "C.UTF-8", "TZ": "UTC",
    "PIP_BREAK_SYSTEM_PACKAGES": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_USER": "1", "PYTHONUNBUFFERED": "1",
    "GOPATH": f"{HOME}/go", "GOCACHE": f"{HOME}/.cache/go", "GOTOOLCHAIN": "auto", "CARGO_HOME": f"{HOME}/.cargo",
    "GEM_HOME": f"{HOME}/.gem", "BUNDLE_PATH": f"{HOME}/.bundle-gems", "BUNDLE_APP_CONFIG": f"{HOME}/.bundle",
    "GRADLE_USER_HOME": f"{HOME}/.gradle", "MAVEN_CONFIG": "", "COMPOSER_HOME": f"{HOME}/.composer",
    "NUGET_PACKAGES": f"{HOME}/.nuget", "DOTNET_CLI_HOME": HOME, "DOTNET_CLI_TELEMETRY_OPTOUT": "1", "DOTNET_NOLOGO": "1",
    "MIX_HOME": f"{HOME}/.mix", "HEX_HOME": f"{HOME}/.hex", "PUB_CACHE": f"{HOME}/.pub-cache",
    "COREPACK_HOME": f"{HOME}/.corepack", "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0", "NPM_CONFIG_UPDATE_NOTIFIER": "false",
    "NEXT_TELEMETRY_DISABLED": "1", "ELECTRON_DISABLE_SANDBOX": "1", "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1",
    "PUPPETEER_SKIP_DOWNLOAD": "1", "CYPRESS_INSTALL_BINARY": "0",
}
TOOL_PATHS = [f"{HOME}/.local/bin", f"{HOME}/go/bin", f"{HOME}/.cargo/bin", f"{HOME}/.gem/bin", f"{HOME}/.dotnet/tools"]


class SandboxError(Exception):
    """Our own setup failed. Says nothing about the application."""


def docker(*args, timeout=600, stdin=None, check=True):
    result = subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace", timeout=timeout, input=stdin)
    if check and result.returncode:
        raise SandboxError(f"docker {args[0]}: {(result.stderr or result.stdout).strip()[-1500:]}")
    return result


def dockerfile(image, packages, php_extensions, node, desktop):
    """The toolchain image. All values are checked by recipe.problems before they get here."""
    lines = [f"FROM {image}", "USER root"]
    packages = sorted({*packages, *(["xvfb", "x11-utils", "imagemagick", "dbus-x11"] if desktop else [])})
    if packages:
        lines.append("RUN apt-get update && apt-get install -y --no-install-recommends " + " ".join(packages)
                     + " && rm -rf /var/lib/apt/lists/*")
    family = image.split(":")[0]
    if family == "php":
        lines += ["COPY --from=composer:2 /usr/bin/composer /usr/local/bin/composer",
                  "COPY --from=mlocati/php-extension-installer:2 /usr/bin/install-php-extensions /usr/local/bin/",
                  "RUN install-php-extensions " + " ".join(sorted({"zip", *php_extensions}))]
    if node and family != "node":
        lines += [f"COPY --from=node:{node}-bookworm-slim /usr/local/bin/node /usr/local/bin/node",
                  f"COPY --from=node:{node}-bookworm-slim /usr/local/lib/node_modules /usr/local/lib/node_modules",
                  "RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm && "
                  "ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx"]
    if node or family == "node":
        lines.append("RUN corepack --version >/dev/null 2>&1 || npm install -g --force corepack; corepack enable")
    lines.append(f"RUN useradd --uid {USER} --home-dir {HOME} --no-create-home --shell /bin/bash sandbox")  # .NET images already have a user "app"
    if family.startswith("ghcr.io/cirruslabs/"):  # these SDKs write into their own folder
        lines.append(f"RUN for dir in /sdks /opt/android-sdk-linux; do [ ! -d $dir ] || chown -R {USER} $dir; done")
    return "\n".join(lines) + "\n"


class Sandbox:
    def __init__(self, folder, image, services=()):
        self.name = f"ab-{secrets.token_hex(4)}"
        self.folder, self.image, self.services = Path(folder), image, services
        self.mount = self.folder / "mount"
        self.hosts, self.offline = [], False
        self.path = None

    def __enter__(self):
        try:
            self._open()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_):
        self.close()

    def _open(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.mount.mkdir(exist_ok=True)
        disk = self.folder / "disk.img"
        for command in (["truncate", "-s", DISK, str(disk)], ["mkfs.ext4", "-q", "-m", "0", "-F", str(disk)],
                        ["sudo", "mount", "-o", "loop,nosuid,nodev", str(disk), str(self.mount)],
                        ["sudo", "chmod", "0777", str(self.mount)]):
            subprocess.run(command, check=True, capture_output=True)
        for name in ("app", "home", "tmp"):
            (self.mount / name).mkdir()
        # isolated: not even the host gets an address in this network
        docker("network", "create", "--internal", "-o", "com.docker.network.bridge.gateway_mode_ipv4=isolated", self.name)
        docker("run", "-d", "--rm", "--name", f"{self.name}-proxy", "-i", "--memory", "256m", "--cap-drop", "ALL", "--read-only",
               "--user", "65534", "-v", f"{HERE / 'images' / 'proxy.py'}:/proxy.py:ro", BASE_IMAGE,
               "sh", "-c", f"exec python3 /proxy.py {PROXY_PORT} <<'HOSTS'\n" + "\n".join(PACKAGE_HOSTS) + "\nHOSTS")
        docker("network", "connect", self.name, f"{self.name}-proxy")
        address = docker("inspect", "-f", "{{(index .NetworkSettings.Networks \"" + self.name + "\").IPAddress}}",
                         f"{self.name}-proxy").stdout.strip()
        self.proxy = f"http://{address}:{PROXY_PORT}"
        docker("run", "-d", "--rm", "--name", f"{self.name}-net", "--network", self.name, "--cap-drop", "ALL", "--read-only",
               "--sysctl", "net.ipv4.ip_unprivileged_port_start=0", BASE_IMAGE, "sleep", "infinity")
        for service in self.services:
            spec = SERVICES[service]
            env = [part for key, value in spec["env"].items() for part in ("-e", f"{key}={value}")]
            if "data" in spec:  # on the disk with the fixed size
                (self.mount / "data" / service).mkdir(parents=True)
                env += ["-v", f"{self.mount}/data/{service}:{spec['data']}"]
            docker("run", "-d", "--rm", "--name", f"{self.name}-{service}", "--network", f"container:{self.name}-net",
                   "--memory", "1g", "--pids-limit", "512", "--security-opt", "no-new-privileges", *env, spec["image"])
        self._start("setup", online=True)
        for service in self.services:
            self.wait_port(SERVICES[service]["port"], 90, service)

    def own(self):
        """Give the copied files to the application's user, and tell Maven, which ignores the usual variables, about the proxy."""
        host = self.proxy.split("/")[2].split(":")[0]
        (self.mount / "home" / ".m2").mkdir()
        (self.mount / "home" / ".m2" / "settings.xml").write_text("<settings><proxies>" + "".join(
            f"<proxy><id>{scheme}</id><active>true</active><protocol>{scheme}</protocol><host>{host}</host><port>{PROXY_PORT}</port>"
            "<nonProxyHosts>localhost</nonProxyHosts></proxy>" for scheme in ("http", "https")) + "</proxies></settings>")
        subprocess.run(["sudo", "chown", "-R", f"{USER}:{USER}", *(str(self.mount / name) for name in ("app", "home", "tmp"))],
                       check=True, capture_output=True)

    def _start(self, phase, online):
        env = dict(ENVIRONMENT)
        if online:
            java = " ".join(f"-D{scheme}.proxyHost={self.proxy.split('/')[2].split(':')[0]} -D{scheme}.proxyPort={PROXY_PORT}"
                            for scheme in ("http", "https"))
            env |= {"HTTP_PROXY": self.proxy, "HTTPS_PROXY": self.proxy, "http_proxy": self.proxy, "https_proxy": self.proxy,
                    "NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1",
                    "YARN_HTTP_PROXY": self.proxy, "YARN_HTTPS_PROXY": self.proxy, "JAVA_TOOL_OPTIONS": java}
        if self.path is None:
            found = docker("image", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", self.image).stdout
            paths = [line[5:] for line in found.splitlines() if line.startswith("PATH=")]
            self.path = ":".join([*TOOL_PATHS, *(paths or ["/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"])])
        env["PATH"] = self.path
        writable = self.image_family().startswith("ghcr.io/cirruslabs/")
        docker("run", "-d", "--rm", "--name", f"{self.name}-app", "--init", "--network", f"container:{self.name}-net",
               "--user", f"{USER}:{USER}", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               *([] if writable else ["--read-only"]), "--memory", MEMORY, "--memory-swap", MEMORY, "--cpus", "3.5",
               "--pids-limit", "2048", "--shm-size", "512m", "-v", f"{self.mount}:/work", "-v", f"{self.mount}/tmp:/tmp",
               "-w", "/work/app", *(part for key, value in env.items() for part in ("-e", f"{key}={value}")),
               "--entrypoint", "sleep", self.image, "infinity")
        self.phase = phase

    def image_family(self):
        return docker("image", "inspect", "-f", '{{index .Config.Labels "base"}}', self.image).stdout.strip()

    def proxy_hosts(self):
        """What the installation asked for, such as "allowed pypi.org" or "refused example.com"."""
        if not self.offline:
            self.hosts = docker("logs", f"{self.name}-proxy", check=False).stdout.splitlines()[:60]
        return self.hosts

    def go_offline(self):
        """End of the installation: a new container without the proxy, and the proxy is gone."""
        self.proxy_hosts()
        self.offline = True
        docker("rm", "-f", f"{self.name}-app", f"{self.name}-proxy")
        self._start("run", online=False)
        self.run("rm -f ~/.m2/settings.xml", 10)  # inside, because the application may have put a link in its place

    def run(self, command, timeout, env=None, terminal=False):
        """Run one command to its end. Returns (exit code, last part of the output). 124 means that the time was over."""
        args = ["docker", "exec", *(["-t"] if terminal else []), *(part for key, value in (env or {}).items() for part in ("-e", f"{key}={value}")),
                f"{self.name}-app", "timeout", *(["--foreground"] if terminal else []), "-k", "5", str(timeout), "bash", "-c", command]
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        tail = deque(maxlen=64)

        def read():
            while data := process.stdout.read1(4096):
                tail.append(data)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        try:
            code = process.wait(timeout + 30)
        except subprocess.TimeoutExpired:
            process.kill()
            code = 124
        reader.join(5)
        if not reader.is_alive():
            process.stdout.close()
        return code, b"".join(tail).decode("utf-8", errors="replace")

    def start(self, command, env=None):
        """Start the application in the background. Its output goes to the limited disk."""
        # A marker shows when the command has ended, and with which code.
        script = f"({command}\n) > /work/run.log 2>&1; echo $? > /work/run.exit"
        docker("exec", "-d", *(part for key, value in (env or {}).items() for part in ("-e", f"{key}={value}")),
               f"{self.name}-app", "bash", "-c", script)

    def exited(self):
        code, output = self.run("cat /work/run.exit 2>/dev/null", 10)
        return int(output) if code == 0 and output.strip().isdigit() else None

    def log(self):
        return self.run("tail -c 20000 /work/run.log 2>/dev/null", 10)[1]

    def wait_port(self, port, seconds, what):
        script = f"for i in $(seq {seconds}); do (exec 3<>/dev/tcp/127.0.0.1/{port}) 2>/dev/null && exit 0; sleep 1; done; exit 1"
        if self.run(script, seconds + 30)[0]:
            raise SandboxError(f"{what} does not answer on port {port}")

    def fetch(self, path, limit):
        """Bytes of a file as the application sees it. The host never opens files that the application controls."""
        result = subprocess.run(["docker", "exec", f"{self.name}-app", "timeout", "20", "head", "-c", str(limit + 1), path],
                                capture_output=True, timeout=60)
        return result.stdout if result.returncode == 0 and len(result.stdout) <= limit else None

    def check(self, arguments, output, timeout=300, files=False):
        """Run the browser check in the application's network. Results are written to output."""
        output = Path(output)
        output.mkdir(parents=True, exist_ok=True)
        output.chmod(0o777)
        mounts = ["-v", f"{output}:/out"] + (["-v", f"{self.mount}:/work:ro"] if files else [])
        return docker("run", "--rm", "--network", f"container:{self.name}-net", "--memory", "3g", "--cpus", "2", "--shm-size", "1g",
                      "--pids-limit", "1024", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", *mounts, CHECK_IMAGE,
                      "timeout", "-k", "5", str(timeout), "node", "check.mjs", arguments, timeout=timeout + 60, check=False)

    def close(self):
        names = ["app", "proxy", *self.services, "net"]
        docker("rm", "-f", "-v", *(f"{self.name}-{name}" for name in names), check=False)
        docker("network", "rm", self.name, check=False)
        subprocess.run(["sudo", "umount", "-l", str(self.mount)], capture_output=True)
        (self.folder / "disk.img").unlink(missing_ok=True)


def build_toolchain(name, recipe):
    text = dockerfile(recipe["image"], recipe["packages"], recipe["php_extensions"], recipe["node"], recipe["app_type"] == "desktop")
    result = docker("build", "-q", "--label", f"base={recipe['image'].split(':')[0]}", "-t", name, "-", stdin=text, timeout=900, check=False)
    return result.returncode, (result.stderr or "")[-4000:]


def quote(text):
    return shlex.quote(text)


def visible(text):
    """Terminal output without colors and control characters."""
    text = re.sub(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07", "", text)
    return "".join(char for char in text.replace("\r", "\n") if char in "\n\t" or char.isprintable())


def wait_until(condition, seconds, pause=1.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if result := condition():
            return result
        time.sleep(pause)
    return None
