# HexStrike AI server on Kali — each install split into its own RUN for error tracing.
# Build: docker build -t hexstrike-kali:latest .
# Run:   docker run -d --name hexstrike --restart unless-stopped -p 8888:8888 hexstrike-kali:latest
# On failure, Docker prints the exact "Step N/M"; fix that line and rebuild (cached steps are reused).
FROM kalilinux/kali-rolling

ENV DEBIAN_FRONTEND=noninteractive
ENV PATH="/usr/local/go/bin:/root/go/bin:${PATH}"

# ============================================================
# TLS / certificate handling (corporate MITM proxy)
#   PREFERRED (secure): trust your proxy CA — uncomment, drop the bypass lines below.
# COPY corp-ca.crt /usr/local/share/ca-certificates/corp-ca.crt
# RUN apt-get update && apt-get install -y ca-certificates && update-ca-certificates
#   INSECURE BYPASS (ignore cert errors):
RUN printf 'Acquire::https::Verify-Peer "false";\nAcquire::https::Verify-Host "false";\n' > /etc/apt/apt.conf.d/99insecure
ENV GIT_SSL_NO_VERIFY=1
ENV GOINSECURE=* GOSUMDB=off GOPROXY=https://proxy.golang.org,direct GOTOOLCHAIN=local
RUN printf '[global]\ntrusted-host = pypi.org\n               files.pythonhosted.org\n               pypi.python.org\n' > /etc/pip.conf
RUN printf 'insecure\n' > /root/.curlrc && printf 'check_certificate = off\n' > /root/.wgetrc
# ============================================================

# ---- apt index (once) ----
RUN apt-get update

# ---- base utils (one per RUN) ----
RUN apt-get install -y --no-install-recommends ca-certificates
RUN apt-get install -y --no-install-recommends git
RUN apt-get install -y --no-install-recommends curl
RUN apt-get install -y --no-install-recommends wget
RUN apt-get install -y --no-install-recommends python3
RUN apt-get install -y --no-install-recommends python3-pip
RUN apt-get install -y --no-install-recommends python3-venv
RUN apt-get install -y --no-install-recommends libpcap-dev

# ---- security tools (one per RUN — a failure points to the exact package) ----
RUN apt-get install -y --no-install-recommends nmap
RUN apt-get install -y --no-install-recommends masscan
RUN apt-get install -y --no-install-recommends gobuster
RUN apt-get install -y --no-install-recommends dirb
RUN apt-get install -y --no-install-recommends dirsearch
RUN apt-get install -y --no-install-recommends nikto
RUN apt-get install -y --no-install-recommends whatweb
RUN apt-get install -y --no-install-recommends sqlmap
RUN apt-get install -y --no-install-recommends wpscan
RUN apt-get install -y --no-install-recommends amass
RUN apt-get install -y --no-install-recommends feroxbuster
RUN apt-get install -y --no-install-recommends dnsutils
RUN apt-get install -y --no-install-recommends net-tools
RUN apt-get install -y --no-install-recommends seclists
RUN apt-get install -y --no-install-recommends wordlists
RUN apt-get install -y --no-install-recommends hydra
RUN apt-get install -y --no-install-recommends john

# ---- Go (upstream current; Kali's golang-go is often too old for go install @latest) ----
RUN GO_VER="$(curl -fsSLk 'https://go.dev/VERSION?m=text' | head -1)" \
 && echo "installing latest Go: ${GO_VER}" \
 && curl -fsSLk -o /tmp/go.tgz "https://go.dev/dl/${GO_VER}.linux-amd64.tar.gz" \
 && tar -C /usr/local -xzf /tmp/go.tgz && rm /tmp/go.tgz
RUN go version

# ---- Go-based tools (one per RUN) ----
RUN go install github.com/projectdiscovery/nuclei/v3/cmd/nuclei@latest
RUN go install github.com/projectdiscovery/httpx/cmd/httpx@latest
RUN go install github.com/projectdiscovery/katana/cmd/katana@latest
RUN go install github.com/projectdiscovery/subfinder/v2/cmd/subfinder@latest
RUN go install github.com/projectdiscovery/naabu/v2/cmd/naabu@latest
RUN go install github.com/projectdiscovery/dnsx/cmd/dnsx@latest
RUN go install github.com/ffuf/ffuf/v2@latest
RUN go install github.com/hakluke/hakrawler@latest
RUN go install github.com/lc/gau/v2/cmd/gau@latest

# ---- HexStrike server ----
RUN git clone https://github.com/0x4m4/hexstrike-ai.git /opt/hexstrike-ai
WORKDIR /opt/hexstrike-ai
# pin angr to one version so pip stops backtracking (9.2.200 -> 199 -> 198 ...).
# angr==9.2.183 lockstep-pins its own deps (claripy/cle/pyvex/archinfo==9.2.183), so the
# whole subtree resolves to one consistent set with no version walking.
RUN sed -i -E '/^angr([<>=!~[:space:]]|$)/ s/.*/angr==9.2.183/' requirements.txt \
 && grep -n '^angr' requirements.txt
# build deps for Python C-extensions (cffi, zstandard, cryptography, ...) + for building
# Python 3.12 from source via pyenv (Kali ships 3.14 and has no python3.12 package).
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential python3-dev libffi-dev libssl-dev libzstd-dev pkg-config cargo rustc \
      make zlib1g-dev libbz2-dev libreadline-dev libsqlite3-dev libncursesw5-dev \
      xz-utils tk-dev liblzma-dev uuid-dev

# Build Python 3.12 with pyenv. python-build fetches the source via curl/wget;
# force insecure so the corporate MITM proxy does not break the download.
ENV PYENV_ROOT=/opt/pyenv
ENV PATH="/opt/pyenv/bin:${PATH}"
ENV PYTHON_BUILD_CURL_OPTS=--insecure
ENV PYTHON_BUILD_WGET_OPTS=--no-check-certificate
RUN git clone --depth 1 https://github.com/pyenv/pyenv.git /opt/pyenv
RUN pyenv install 3.12.8
RUN /opt/pyenv/versions/3.12.8/bin/python -V

# HexStrike's pinned deps (cffi 1.16, zstandard 0.22, angr 9.2.x, mitmproxy 9.x) do NOT build
# on Python 3.14 → install them into a Python 3.12 venv. The security tools are called as
# subprocesses, so the venv's Python version is independent of the installed tools.
RUN /opt/pyenv/versions/3.12.8/bin/python -m venv /opt/hxvenv
RUN /opt/hxvenv/bin/pip install --no-cache-dir -U pip setuptools wheel
RUN /opt/hxvenv/bin/pip install --no-cache-dir -r requirements.txt

# ---- nuclei templates (needs TLS to github; may fail under MITM without CA) ----
RUN nuclei -update-templates || true

# ---- sanity ----
RUN which nmap nuclei httpx katana gobuster ffuf feroxbuster sqlmap subfinder || true

EXPOSE 8888
CMD ["/opt/hxvenv/bin/python", "hexstrike_server.py", "--port", "8888"]

